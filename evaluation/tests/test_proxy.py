import json
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from evaluation.fake_upstream import FakeUpstream
from evaluation.proxy import Limits, Meter, ProxyServer, Refused

PROXY_PORT = 8192
UPSTREAM_PORT = 8193
KEY = "sk-this-must-never-be-kept"

SCHEMA = {"type": "object", "properties": {"severity": {"enum": ["high"]}}}
CHAT = {
    "model": "test-model",
    "messages": [{"role": "user", "content": "hello"}],
    "response_format": {"type": "json_schema", "json_schema": {"name": "x", "schema": SCHEMA}},
}


def limits(**changes) -> Limits:
    values = {
        "model": "test-model",
        "input_price": 1.0,
        "output_price": 2.0,
        "max_calls": 10,
        "max_cost": 1.0,
        "max_output_tokens": 100,
    }
    return Limits(**values | changes)


@contextmanager
def running(meter: Meter, **upstream_options):
    upstream = FakeUpstream(UPSTREAM_PORT, **upstream_options)
    threading.Thread(target=upstream.serve_forever, args=(0.02,), daemon=True).start()
    try:
        with ProxyServer(PROXY_PORT, f"http://127.0.0.1:{UPSTREAM_PORT}/v1", meter):
            yield upstream
    finally:
        upstream.shutdown()
        upstream.server_close()


def call(body: dict = CHAT, path: str = "/chat/completions") -> tuple[int, dict]:
    headers = {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}
    request = Request(f"http://127.0.0.1:{PROXY_PORT}/v1{path}", json.dumps(body).encode(), headers)
    try:
        with urlopen(request) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


def test_counts_calls_tokens_and_cost():
    meter = Meter(limits())
    with running(meter) as upstream:
        status, answer = call()
        usage = meter.finish_report()

    assert status == 200
    assert json.loads(answer["choices"][0]["message"]["content"]) == {"severity": "high"}
    assert usage.calls == 1
    assert usage.input_tokens == answer["usage"]["prompt_tokens"] > 0
    assert usage.cost == pytest.approx((usage.input_tokens + 2 * usage.output_tokens) / 1_000_000)
    assert upstream.had_key == [True]


def test_counts_the_responses_endpoint_too():
    meter = Meter(limits())
    body = {"model": "test-model", "input": "hello", "text": {"format": {"type": "json_schema", "schema": SCHEMA}}}
    with running(meter) as upstream:
        _, answer = call(body, "/responses")

    assert meter.total.input_tokens == answer["usage"]["input_tokens"] > 0
    assert upstream.requests[0]["max_output_tokens"] == 100


def test_usage_is_kept_per_report_and_in_total():
    meter = Meter(limits())
    with running(meter):
        call()
        assert meter.finish_report().calls == 1
        meter.start_report()
        call()
        call()

    assert meter.finish_report().calls == 2
    assert meter.total.calls == 3


def test_call_limit_stops_the_call_before_it_is_sent():
    meter = Meter(limits(max_calls=2))
    with running(meter) as upstream:
        statuses = [call()[0] for _ in range(4)]

    assert statuses == [200, 200, 403, 403]
    assert len(upstream.requests) == 2
    assert "Call limit" in meter.refusal


def test_spending_limit_stops_the_call_before_it_is_sent():
    # The answer cap alone could cost 100 * 2 / 1,000,000 = 0.0002 dollars.
    meter = Meter(limits(max_cost=0.0001))
    with running(meter) as upstream:
        status, _ = call()

    assert status == 403
    assert upstream.requests == []
    assert "spending limit" in meter.refusal


def test_parallel_calls_cannot_pass_the_spending_limit_together():
    maximum = 0.0013
    meter = Meter(limits(max_cost=maximum))
    with ThreadPoolExecutor(8) as pool:
        def try_to_reserve(_):
            try:
                return meter.reserve(request_bytes=200)
            except Refused:
                return 0.0

        reserved = list(pool.map(try_to_reserve, range(8)))

    # Each call could cost 0.0004, so only three fit.
    assert sum(amount > 0 for amount in reserved) == 3
    assert sum(reserved) <= maximum


def test_answer_length_is_capped_but_a_lower_wish_is_kept():
    with running(Meter(limits())) as upstream:
        call()
        call(CHAT | {"max_tokens": 5000})
        call(CHAT | {"max_completion_tokens": 7})

    assert upstream.requests[0]["max_completion_tokens"] == 100
    assert upstream.requests[1]["max_tokens"] == 100
    assert upstream.requests[2]["max_completion_tokens"] == 7


@pytest.mark.parametrize(
    ("body", "path"),
    [
        (CHAT | {"model": "expensive-model"}, "/chat/completions"),
        (CHAT | {"stream": True}, "/chat/completions"),
        (CHAT | {"n": 5}, "/chat/completions"),
        (CHAT, "/images/generations"),
    ],
)
def test_refuses_calls_it_cannot_price(body, path):
    meter = Meter(limits())
    with running(meter) as upstream:
        assert call(body, path)[0] == 403

    assert upstream.requests == []
    assert meter.total.calls == 0


def test_an_answer_without_usage_counts_as_the_worst_case():
    meter = Meter(limits())
    with running(meter, reply={"choices": []}):
        call()

    assert meter.total.cost > limits().cost(0, 100)


def test_an_error_from_the_provider_costs_nothing_and_is_passed_on():
    meter = Meter(limits())
    with running(meter, status=429, reply={"error": {"message": "slow down"}}):
        assert call()[0] == 429

    assert meter.total.failed_calls == 1
    assert meter.total.cost == 0


def test_cut_off_answers_are_counted():
    meter = Meter(limits())
    with running(meter, reply={"choices": [{"finish_reason": "length"}], "usage": {"prompt_tokens": 1}}):
        call()

    assert meter.total.cut_off_answers == 1


def test_the_key_is_never_kept_or_printed(capfd):
    meter = Meter(limits(max_calls=1))
    with running(meter):
        call()
        _, refusal = call()

    printed = capfd.readouterr()
    everything = printed.out + printed.err + json.dumps(refusal) + repr(meter.total_as_dict()) + meter.refusal
    assert KEY not in everything


@pytest.mark.parametrize("bad", [{"input_price": 0}, {"output_price": -1}, {"max_cost": float("nan")}, {"max_calls": 0}])
def test_prices_and_limits_must_be_above_zero(bad):
    with pytest.raises(ValueError):
        limits(**bad)

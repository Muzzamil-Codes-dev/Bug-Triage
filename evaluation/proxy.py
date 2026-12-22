"""A local proxy that counts model calls and stops them at a limit.

The app under test sends its OpenAI requests here (OPENAI_BASE_URL). The proxy
checks the limits, passes the request on, and adds up calls, tokens and cost.
Both app versions go through it, so both are measured in the same way.

The API key passes through in the Authorization header. It is never logged,
stored or put in an error message. Request and response texts are not kept either.
"""

import json
import math
import threading
import time
from dataclasses import asdict, dataclass
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

# Endpoint -> the request field that caps the length of an answer.
ENDPOINTS = {
    "/chat/completions": "max_completion_tokens",
    "/responses": "max_output_tokens",
}
FORWARDED_HEADERS = ("Authorization", "Content-Type", "OpenAI-Organization", "OpenAI-Project")
UPSTREAM_TIMEOUT_SECONDS = 300


class Refused(Exception):
    """The proxy will not pass this call on."""


@dataclass(frozen=True)
class Limits:
    model: str
    input_price: float  # USD per million tokens
    output_price: float  # USD per million tokens
    max_calls: int
    max_cost: float  # USD
    max_output_tokens: int  # per call

    def __post_init__(self):
        numbers = (self.input_price, self.output_price, self.max_calls, self.max_cost, self.max_output_tokens)
        # A price of zero would switch the spending limit off without a word.
        if not all(math.isfinite(number) and number > 0 for number in numbers):
            raise ValueError("Prices and limits must be numbers above zero.")

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        return (input_tokens * self.input_price + output_tokens * self.output_price) / 1_000_000


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    model_seconds: float = 0.0
    failed_calls: int = 0
    cut_off_answers: int = 0


class Meter:
    """Counts usage for the whole run and for the current report."""

    def __init__(self, limits: Limits):
        self.limits = limits
        self.total = Usage()
        self.report = Usage()
        self.refusal: str | None = None
        self._reserved = 0.0
        self._running = 0
        self._changed = threading.Condition()

    def start_report(self) -> None:
        with self._changed:
            self.report = Usage()

    def finish_report(self, timeout: float = 30) -> Usage:
        """Usage of the current report, once its last call has returned."""
        with self._changed:
            if not self._changed.wait_for(lambda: self._running == 0, timeout):
                raise TimeoutError("A model call is still running after the report finished.")
            return self.report

    def refuse(self, reason: str) -> Refused:
        with self._changed:
            self.refusal = self.refusal or reason
        return Refused(reason)

    def reserve(self, request_bytes: int) -> float:
        """Sets aside the most this call can cost, or refuses the call.

        A token is at least one byte, so the request size is a safe upper bound
        for input tokens. Calls run in parallel, so checking only what has
        already been spent would let several calls slip past the limit together.
        """
        worst_cost = self.limits.cost(request_bytes, self.limits.max_output_tokens)
        with self._changed:
            if self.total.calls >= self.limits.max_calls:
                reason = f"Call limit of {self.limits.max_calls} reached."
            elif self.total.cost + self._reserved + worst_cost > self.limits.max_cost:
                reason = f"The next call could pass the spending limit of ${self.limits.max_cost}."
            else:
                self._reserved += worst_cost
                self._running += 1
                self.total.calls += 1
                self.report.calls += 1
                return worst_cost
        raise self.refuse(reason)

    def settle(self, reserved: float, seconds: float, status: int | None, answer: dict) -> None:
        """Replaces the reserved cost with the real one."""
        tokens = answer.get("usage") or {}
        input_tokens = tokens.get("prompt_tokens", tokens.get("input_tokens", 0))
        output_tokens = tokens.get("completion_tokens", tokens.get("output_tokens", 0))
        if tokens:
            cost = self.limits.cost(input_tokens, output_tokens)
        elif status is not None and status >= 400:
            cost = 0.0  # the provider refused the request, so nothing was generated
        else:
            cost = reserved  # we cannot tell what it cost, so assume the worst
        choices = answer.get("choices") or [{}]
        cut_off = answer.get("status") == "incomplete" or choices[0].get("finish_reason") == "length"

        with self._changed:
            self._reserved -= reserved
            self._running -= 1
            for usage in (self.total, self.report):
                usage.input_tokens += input_tokens
                usage.output_tokens += output_tokens
                usage.cost += cost
                usage.model_seconds += seconds
                usage.failed_calls += status != 200
                usage.cut_off_answers += cut_off
            self._changed.notify_all()

    def total_as_dict(self) -> dict:
        with self._changed:
            return asdict(self.total)


def prepare_request(meter: Meter, path: str, raw: bytes) -> bytes:
    """Checks a request and caps its answer length, so its cost has an upper bound."""
    if path not in ENDPOINTS:
        raise meter.refuse(f"Unsupported endpoint {path}.")
    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise meter.refuse("The request is not a JSON object.")
    if body.get("model") != meter.limits.model:
        raise meter.refuse(f"The app asked for model {body.get('model')!r}, but the prices are for {meter.limits.model!r}.")
    if body.get("stream") or body.get("n") not in (None, 1):
        raise meter.refuse("Streaming and several answers per call are not supported.")

    field = "max_tokens" if "max_tokens" in body else ENDPOINTS[path]
    body[field] = min(body.get(field) or meter.limits.max_output_tokens, meter.limits.max_output_tokens)
    return json.dumps(body, ensure_ascii=False).encode()


class ProxyHandler(BaseHTTPRequestHandler):
    server: "ProxyServer"

    def do_POST(self):
        meter = self.server.meter
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            path = urlsplit(self.path).path.removeprefix("/v1")
            body = prepare_request(meter, path, raw)
            reserved = meter.reserve(len(body))
        except Refused as error:
            # OpenAI clients do not retry a 403, so a refused call stays one call.
            self._answer(403, json.dumps({"error": {"message": str(error), "code": "evaluation_refused"}}).encode())
            return

        started = time.monotonic()
        status, payload, answer = None, b"", {}
        try:
            status, payload = self._send_upstream(path, body)
            parsed = json.loads(payload)
            answer = parsed if isinstance(parsed, dict) else {}
        except (OSError, HTTPException, ValueError):
            pass  # settle() counts it as a failed call
        finally:
            meter.settle(reserved, time.monotonic() - started, status, answer)

        if status is None:
            self._answer(502, b'{"error": {"message": "The model service could not be reached."}}')
        else:
            self._answer(status, payload)

    def _send_upstream(self, path: str, body: bytes) -> tuple[int, bytes]:
        upstream = urlsplit(self.server.upstream)
        connection_type = HTTPSConnection if upstream.scheme == "https" else HTTPConnection
        connection = connection_type(upstream.netloc, timeout=UPSTREAM_TIMEOUT_SECONDS)
        headers = {name: self.headers[name] for name in FORWARDED_HEADERS if self.headers[name]}
        try:
            connection.request("POST", upstream.path.rstrip("/") + path, body, headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def _answer(self, status: int, payload: bytes) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except ConnectionError:
            pass  # the app stopped waiting

    def log_message(self, format, *args):
        """Keeps request details out of the terminal."""


class ProxyServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, upstream: str, meter: Meter):
        super().__init__(("127.0.0.1", port), ProxyHandler)
        self.upstream = upstream
        self.meter = meter

    def __enter__(self):
        threading.Thread(target=self.serve_forever, args=(0.05,), daemon=True).start()
        return self

    def __exit__(self, *_):
        self.shutdown()
        self.server_close()

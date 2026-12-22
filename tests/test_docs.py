"""Send every curl command in docs/api.md and compare the documented answer."""

import dataclasses
import json
import re
import shlex

from bug_triage.adapters.demo_model import DemoModel
from bug_triage.settings import PROJECT_ROOT

DOCS = (PROJECT_ROOT / "docs" / "api.md").read_text("utf-8")
DOC_ID = "tri_9f2c4e1ab03d"
EXAMPLE = re.compile(r"```bash\n(curl .*?)```(.*?)```json\n(.*?)```", re.DOTALL)


def _send(client, command: str):
    words = shlex.split(command.replace("\\\n", " "))[1:]
    method, url, headers, body = "GET", None, {}, None
    while words:
        word = words.pop(0)
        if word == "-X":
            method = words.pop(0)
        elif word == "-H":
            name, value = words.pop(0).split(": ", 1)
            headers[name] = value
        elif word == "-d":
            body = words.pop(0)
        else:
            url = word.removeprefix("http://127.0.0.1:8000")
    return client.request(method, url, headers=headers, content=body)


def _without_times(text: str):
    return json.loads(re.sub(r"\d{4}-\d\d-\d\dT[\d:]+Z", "TIME", text))


def test_the_examples_are_real(start_api, settings):
    model = DemoModel(delay_seconds=0)
    api = start_api(model, dataclasses.replace(settings, demo=True))
    examples = EXAMPLE.findall(DOCS)
    assert len(examples) == DOCS.count("```bash") == 8

    real_id = None
    for command, prose, documented in examples:
        response = _send(api.client, command.replace(DOC_ID, real_id or DOC_ID))
        if real_id is None:
            real_id = response.json()["id"]
            api.finished({"id": real_id})

        expected = _without_times(documented)
        answer = _without_times(response.text.replace(real_id, DOC_ID))
        if "with these parts changed" in prose:
            answer = {key: answer[key] for key in expected}
        assert response.status_code == int(re.search(r"Status `(\d+)`", prose)[1])
        assert answer == expected

"""A stand-in for the OpenAI API, for free rehearsals and tests.

It fills in whatever JSON schema the app asks for with placeholder values, so
the answers have the right shape and no meaning. Token counts are estimates:
one token for every four bytes.

    uv run python -m evaluation.fake_upstream --port 8191
    uv run python -m evaluation.fake_upstream --port 8191 --say-no
"""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SENTENCE = "Placeholder text of about the length a model would write for one item in this list."


def fill_schema(schema: dict, definitions: dict, yes: bool):
    """A value that fits the schema."""
    if "$ref" in schema:
        return fill_schema(definitions[schema["$ref"].split("/")[-1]], definitions, yes)
    if "enum" in schema:
        return schema["enum"][0]
    if "const" in schema:
        return schema["const"]
    if "anyOf" in schema:
        return fill_schema(schema["anyOf"][0], definitions, yes)
    kind = schema.get("type")
    if kind == "object":
        return {name: fill_schema(part, definitions, yes) for name, part in schema.get("properties", {}).items()}
    if kind == "array":
        # Objects in a list are investigation tasks in the old app: one per type.
        item = schema["items"]
        count = 4 if "$ref" in item or item.get("type") == "object" else 2
        return [fill_schema(item, definitions, yes) for _ in range(count)]
    if kind == "boolean":
        return yes
    if kind in ("number", "integer"):
        return 1
    return SENTENCE


def answer(path: str, body: dict, request_bytes: int, yes: bool) -> dict:
    is_chat = path.endswith("/chat/completions")
    if is_chat:
        schema = body.get("response_format", {}).get("json_schema", {}).get("schema", {})
    else:
        schema = body.get("text", {}).get("format", {}).get("schema", {})
    text = json.dumps(fill_schema(schema, schema.get("$defs", {}), yes))
    used_in, used_out = request_bytes // 4, len(text) // 4
    shared = {"id": "fake", "created": 0, "created_at": 0, "model": body["model"]}
    if is_chat:
        message = {"role": "assistant", "content": text, "refusal": None}
        return shared | {
            "object": "chat.completion",
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            "usage": {"prompt_tokens": used_in, "completion_tokens": used_out, "total_tokens": used_in + used_out},
        }
    content = [{"type": "output_text", "text": text, "annotations": []}]
    return shared | {
        "object": "response",
        "status": "completed",
        "output": [{"type": "message", "id": "msg", "role": "assistant", "status": "completed", "content": content}],
        "parallel_tool_calls": False,
        "tool_choice": "auto",
        "tools": [],
        "usage": {"input_tokens": used_in, "output_tokens": used_out, "total_tokens": used_in + used_out},
    }


class FakeHandler(BaseHTTPRequestHandler):
    server: "FakeUpstream"

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        body = json.loads(raw)
        self.server.requests.append(body)
        self.server.had_key.append("Authorization" in self.headers)
        payload = json.dumps(self.server.reply or answer(self.path, body, len(raw), self.server.yes)).encode()
        self.send_response(self.server.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):
        pass


class FakeUpstream(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, yes: bool = True, status: int = 200, reply: dict | None = None):
        super().__init__(("127.0.0.1", port), FakeHandler)
        self.yes = yes
        self.status = status
        self.reply = reply
        self.requests: list[dict] = []
        self.had_key: list[bool] = []


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8191)
    parser.add_argument(
        "--say-no",
        action="store_true",
        help="answer false to every yes/no field, which makes the old app revise until it gives up",
    )
    options = parser.parse_args()
    print(f"Fake model on http://127.0.0.1:{options.port}/v1")
    FakeUpstream(options.port, yes=not options.say_no).serve_forever()

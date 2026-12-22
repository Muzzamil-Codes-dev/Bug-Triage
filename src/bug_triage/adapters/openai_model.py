"""Calls OpenAI, or any server that speaks the same API."""

import hashlib
from collections.abc import Mapping

import openai
from pydantic import BaseModel

from bug_triage.triage.errors import RunFailed
from bug_triage.triage.ports import ModelReply

# Far more than an answer needs. It stops a runaway answer from costing much.
MAX_OUTPUT_TOKENS = 4000


class OpenAIModel:
    def __init__(
        self,
        api_key: str | None,
        model: str,
        base_url: str | None,
        timeout_seconds: float,
        http_retries: int,
    ):
        self._model = model
        # Without a key the app still starts, so saved triages can be read.
        self._client = (
            openai.OpenAI(
                api_key=api_key,
                base_url=base_url,
                timeout=timeout_seconds,
                max_retries=http_retries,
            )
            if api_key
            else None
        )

    def ask[Answer: BaseModel](
        self,
        instructions: str,
        data: Mapping[str, str],
        answer_type: type[Answer],
    ) -> ModelReply[Answer]:
        if self._client is None:
            raise _unavailable(
                "The server has no OpenAI API key. Set OPENAI_API_KEY, restart "
                "the server and retry."
            )
        try:
            completion = self._client.chat.completions.parse(
                model=self._model,
                temperature=0,
                max_completion_tokens=MAX_OUTPUT_TOKENS,
                messages=[
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": as_blocks(data)},
                ],
                response_format=answer_type,
            )
        except openai.AuthenticationError as error:
            raise _unavailable(
                "The model provider refused the API key. Check OPENAI_API_KEY."
            ) from error
        except openai.PermissionDeniedError as error:
            raise _unavailable(
                "The model provider does not allow this request. Check what the "
                "API key may use."
            ) from error
        except openai.RateLimitError as error:
            raise _unavailable(
                "The model provider is limiting requests, or the account is out "
                "of credit. Wait a little and retry."
            ) from error
        except openai.APIConnectionError as error:  # includes timeouts
            raise _unavailable(
                "The model provider could not be reached in time. Retry in a moment."
            ) from error
        except openai.InternalServerError as error:
            raise _unavailable(
                "The model provider had a problem. Retry in a moment."
            ) from error
        except openai.APIStatusError as error:
            raise _unavailable(
                "The model provider refused the request. Check OPENAI_MODEL."
            ) from error
        # An answer that was cut off, filtered, or not in the agreed shape.
        except (openai.OpenAIError, ValueError) as error:
            raise _bad_answer() from error

        answer = completion.choices[0].message.parsed if completion.choices else None
        if answer is None:
            raise _bad_answer()
        usage = completion.usage
        return ModelReply(
            answer=answer,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
        )


def as_blocks(data: Mapping[str, str]) -> str:
    """Put each text between markers that the text itself cannot contain.

    The marker comes from a hash of the data, so a report cannot fake the end
    of its own block, and the same input still gives the same prompt.
    """
    digest = hashlib.sha256(repr(sorted(data.items())).encode()).hexdigest()[:16]
    return "\n\n".join(
        f"<{name} {digest}>\n{text}\n</{name} {digest}>" for name, text in data.items()
    )


def _unavailable(message: str) -> RunFailed:
    return RunFailed("model_unavailable", message)


def _bad_answer() -> RunFailed:
    return RunFailed(
        "model_bad_answer", "The model did not give a usable answer. Retry the run."
    )

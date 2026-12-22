"""What the triage code needs from the outside world."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from pydantic import BaseModel

from bug_triage.triage.models import Status, Step, Triage


@dataclass(frozen=True)
class ModelReply[Answer: BaseModel]:
    answer: Answer
    input_tokens: int = 0
    output_tokens: int = 0


class ModelClient(Protocol):
    def ask[Answer: BaseModel](
        self,
        instructions: str,
        data: Mapping[str, str],
        answer_type: type[Answer],
    ) -> ModelReply[Answer]:
        """Ask once and return an answer of the given type.

        `data` holds named texts that nobody has vetted, such as the report.
        It is kept apart from the instructions on purpose. Raises RunFailed
        if there is no usable answer.
        """
        ...


class TriageStore(Protocol):
    def open(self) -> None:
        """Prepare the storage for use."""
        ...

    def create(
        self, triage: Triage, idempotency_key: str | None, max_waiting: int
    ) -> Triage:
        """Save a new triage, or return the one already saved under the key.

        Raises TooBusy if `max_waiting` triages are already queued.
        """
        ...

    def get(self, triage_id: str) -> Triage | None: ...

    def find(self, status: Status | None, limit: int, before_id: str | None) -> list[Triage]:
        """Newest first, starting after the triage `before_id`."""
        ...

    def find_similar(self, words: list[str], exclude_id: str, limit: int) -> list[Triage]:
        """Past triages with a result that contain any of the words, best first.

        Leaves out `exclude_id` and rejected triages.
        """
        ...

    def save(
        self, triage: Triage, expected_version: int, max_waiting: int | None = None
    ) -> bool:
        """Save a status change, but only if nobody else made one first.

        Returns False, and changes nothing, if the saved version is not
        `expected_version`. Raises TooBusy if `max_waiting` is given and that
        many triages are already queued.
        """
        ...

    def save_steps(
        self, triage_id: str, version: int, steps: list[Step], updated_at: datetime
    ) -> None:
        """Save progress within a run. This does not change the version."""
        ...

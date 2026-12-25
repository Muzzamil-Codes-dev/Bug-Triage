"""What the triage code needs from the outside world."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel

from bug_triage.triage.actions import Action, Ticket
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
        self,
        triage: Triage,
        expected_version: int,
        max_waiting: int | None = None,
        actions: Sequence[Action] = (),
    ) -> bool:
        """Save a status change, but only if nobody else made one first.

        New `actions` are saved in the same transaction, or not at all.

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


class ActionStore(Protocol):
    def get_action(self, action_id: str) -> Action | None: ...

    def actions_of(self, triage_id: str) -> list[Action]:
        """In the order they were planned."""
        ...

    def next_action(self) -> Action | None:
        """The oldest action that is queued, or running and cut off."""
        ...

    def save_actions(self, actions: Sequence[Action]) -> bool:
        """Save changed actions, each with a version one above the saved one.

        Returns False, and changes nothing, if any of them has moved on.
        """
        ...

    def tickets_of(self, triage_ids: Sequence[str], tracker: str) -> dict[str, Ticket]:
        """The tickets in this tracker, by triage id. Leaves out those without."""
        ...


class Tracker(Protocol):
    """A ticket system.

    Both actions can be repeated safely: they look for the action's id first, and
    do nothing if it is already there. They raise TrackerError if they fail.
    """

    @property
    def name(self) -> Literal["practice", "github"]: ...

    @property
    def place(self) -> str:
        """The tracker and the project in it. Tickets only mean something there."""
        ...

    def open(self) -> None:
        """Prepare for use."""
        ...

    def create_ticket(self, action: Action) -> Ticket: ...

    def comment(self, action: Action, ticket: Ticket, urgent: bool) -> None:
        """Add a comment, and mark the ticket as urgent if asked."""
        ...

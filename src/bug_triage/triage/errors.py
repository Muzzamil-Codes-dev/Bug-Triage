"""What can go wrong, in the words of the triage rules rather than HTTP."""


class TriageError(Exception):
    """Base class. The message is written for the person using the app."""


class TriageNotFound(TriageError):
    def __init__(self, triage_id: str):
        super().__init__(f"There is no triage with the id {triage_id}.")


class StaleVersion(TriageError):
    pass


class NotReviewable(TriageError):
    pass


class NotRetryable(TriageError):
    pass


class ActionNotFound(TriageError):
    def __init__(self, action_id: str):
        super().__init__(f"There is no action with the id {action_id}.")


class StaleAction(TriageError):
    pass


class NotDecidable(TriageError):
    pass


class TicketNotReady(TriageError):
    pass


class ActionNotRetryable(TriageError):
    pass


class IdempotencyKeyReused(TriageError):
    pass


class TooBusy(TriageError):
    pass


class InvalidInput(TriageError):
    """A value that has the right shape but that the rules do not allow."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


class RunFailed(Exception):
    """Stops a run. The code and message are saved and shown to the user."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class TrackerError(Exception):
    """The ticket system did not do it. The message is shown to people.

    `temporary` means that the same request may work a little later. The message
    must never hold what the ticket system answered, which nobody has vetted.
    """

    def __init__(self, code: str, message: str, temporary: bool):
        super().__init__(message)
        self.code = code
        self.temporary = temporary

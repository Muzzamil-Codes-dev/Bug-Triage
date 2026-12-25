"""A ticket system that is only a few tables, to try the app without a real one."""

from pathlib import Path

from bug_triage.adapters.sqlite_file import connect, write
from bug_triage.triage.actions import Action, Ticket

SCHEMA = """
CREATE TABLE IF NOT EXISTS practice_tickets (
    number     INTEGER PRIMARY KEY AUTOINCREMENT,
    action_id  TEXT NOT NULL UNIQUE,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,
    urgent     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS practice_comments (
    action_id  TEXT PRIMARY KEY,
    number     INTEGER NOT NULL REFERENCES practice_tickets (number),
    body       TEXT NOT NULL
);
"""


class PracticeTracker:
    name = "practice"
    place = "practice"

    def __init__(self, path: Path):
        self._path = path

    def open(self) -> None:
        with connect(self._path) as db:
            db.executescript(SCHEMA)

    def create_ticket(self, action: Action) -> Ticket:
        with write(self._path) as db:
            # An earlier attempt may already have made the ticket.
            row = db.execute(
                "SELECT number FROM practice_tickets WHERE action_id = ?", (action.id,)
            ).fetchone()
            number = (
                row["number"]
                if row
                else db.execute(
                    "INSERT INTO practice_tickets (action_id, title, body) "
                    "VALUES (?, ?, ?)",
                    (action.id, action.title, action.body),
                ).lastrowid
            )
        return Ticket(ref=f"PT-{number}", url=None)

    def comment(self, action: Action, ticket: Ticket, urgent: bool) -> None:
        number = int(ticket.ref.removeprefix("PT-"))
        with write(self._path) as db:
            db.execute(
                "INSERT INTO practice_comments (action_id, number, body) "
                "VALUES (?, ?, ?) ON CONFLICT (action_id) DO NOTHING",
                (action.id, number, action.body),
            )
            if urgent:
                db.execute(
                    "UPDATE practice_tickets SET urgent = 1 WHERE number = ?", (number,)
                )

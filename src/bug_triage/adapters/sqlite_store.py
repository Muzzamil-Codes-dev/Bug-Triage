"""Saves triages in one SQLite file."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from bug_triage.triage.errors import TooBusy
from bug_triage.triage.models import Status, Step, Triage

SCHEMA = """
CREATE TABLE IF NOT EXISTS triages (
    position        INTEGER PRIMARY KEY AUTOINCREMENT,
    id              TEXT NOT NULL UNIQUE,
    status          TEXT NOT NULL,
    version         INTEGER NOT NULL,
    report          TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    steps           TEXT NOT NULL,
    result          TEXT,
    error           TEXT,
    reviews         TEXT NOT NULL,
    idempotency_key TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS triages_by_status ON triages (status, position);

-- Full-text index. Its rowid is the position of the triage.
CREATE VIRTUAL TABLE IF NOT EXISTS triage_search
    USING fts5(title, summary, report, tokenize = 'porter unicode61');

-- Index triages that were saved before this table existed.
INSERT INTO triage_search (rowid, title, summary, report)
    SELECT position, coalesce(result ->> 'title', ''),
           coalesce(result ->> 'summary', ''), report
    FROM triages
    WHERE position NOT IN (SELECT rowid FROM triage_search);
"""

# These columns hold JSON. The rest hold plain values.
JSON_COLUMNS = ("steps", "result", "error", "reviews")
COLUMNS = (
    "id", "status", "version", "report", "created_at", "updated_at", *JSON_COLUMNS,
)  # fmt: skip


class SqliteStore:
    def __init__(self, path: Path):
        self._path = path

    def open(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            _require_full_text_search(db)
            # Lets people read while a run is saving its progress.
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)

    def create(
        self, triage: Triage, idempotency_key: str | None, max_waiting: int
    ) -> Triage:
        with self._write() as db:
            if idempotency_key is not None:
                row = db.execute(
                    "SELECT * FROM triages WHERE idempotency_key = ?", (idempotency_key,)
                ).fetchone()
                if row:
                    return _to_triage(row)
            _check_queue(db, max_waiting)
            inserted = db.execute(
                f"INSERT INTO triages ({', '.join(COLUMNS)}, idempotency_key) "
                f"VALUES ({', '.join('?' for _ in COLUMNS)}, ?)",
                (*_to_row(triage).values(), idempotency_key),
            )
            db.execute(
                "INSERT INTO triage_search (rowid, title, summary, report) "
                "VALUES (?, '', '', ?)",
                (inserted.lastrowid, triage.report),
            )
        return triage

    def get(self, triage_id: str) -> Triage | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM triages WHERE id = ?", (triage_id,)
            ).fetchone()
        return _to_triage(row) if row else None

    def find(self, status: Status | None, limit: int, before_id: str | None) -> list[Triage]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT * FROM triages
                WHERE (:status IS NULL OR status = :status)
                  AND (:before_id IS NULL OR position <
                       (SELECT position FROM triages WHERE id = :before_id))
                ORDER BY position DESC
                LIMIT :limit
                """,
                {"status": status, "before_id": before_id, "limit": limit},
            ).fetchall()
        return [_to_triage(row) for row in rows]

    def find_similar(self, words: list[str], exclude_id: str, limit: int) -> list[Triage]:
        if not words:
            return []
        # A quoted string is plain text to FTS5, so words from a report such as
        # NOT, or a stray quote mark, cannot act as search operators.
        query = " OR ".join('"' + word.replace('"', '""') + '"' for word in words)
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT triages.*
                FROM triage_search JOIN triages ON position = triage_search.rowid
                WHERE triage_search MATCH ?
                  AND id != ? AND status != 'rejected' AND triages.result IS NOT NULL
                ORDER BY bm25(triage_search, 3.0, 2.0, 1.0)
                LIMIT ?
                """,
                (query, exclude_id, limit),
            ).fetchall()
        return [_to_triage(row) for row in rows]

    def save(
        self, triage: Triage, expected_version: int, max_waiting: int | None = None
    ) -> bool:
        row = _to_row(triage)
        with self._write() as db:
            if max_waiting is not None:
                _check_queue(db, max_waiting)
            # The version is compared in the UPDATE itself, so of two people
            # who save at the same moment, only one can win.
            updated = db.execute(
                """
                UPDATE triages
                SET status = :status, version = :version, updated_at = :updated_at,
                    steps = :steps, result = :result, error = :error,
                    reviews = :reviews
                WHERE id = :id AND version = :expected_version
                """,
                {**row, "expected_version": expected_version},
            )
            if updated.rowcount == 0:
                return False
            if triage.result:
                db.execute(
                    "UPDATE triage_search SET title = ?, summary = ? WHERE rowid = "
                    "(SELECT position FROM triages WHERE id = ?)",
                    (triage.result.title, triage.result.summary, triage.id),
                )
            return True

    def save_steps(
        self, triage_id: str, version: int, steps: list[Step], updated_at: datetime
    ) -> None:
        with self._write() as db:
            db.execute(
                "UPDATE triages SET steps = ?, updated_at = ? "
                "WHERE id = ? AND version = ?",
                (
                    json.dumps([step.model_dump() for step in steps]),
                    updated_at.isoformat(),
                    triage_id,
                    version,
                ),
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """A connection for one operation, so threads never share one."""
        db = sqlite3.connect(self._path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        """A transaction that takes the write lock at the start.

        Whatever it reads therefore stays true until it is done writing.
        """
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")


def _require_full_text_search(db: sqlite3.Connection) -> None:
    """Some builds of SQLite leave FTS5 out. Say so instead of failing later."""
    enabled = db.execute("SELECT sqlite_compileoption_used('ENABLE_FTS5')").fetchone()[0]
    if not enabled:
        raise RuntimeError(
            "This Python has a SQLite without FTS5, which the duplicate search "
            "needs. Install Python with `uv python install` and try again."
        )


def _check_queue(db: sqlite3.Connection, max_waiting: int) -> None:
    waiting = db.execute(
        "SELECT count(*) FROM triages WHERE status = 'queued'"
    ).fetchone()[0]
    if waiting >= max_waiting:
        raise TooBusy(
            f"{waiting} triages are already waiting to run. Try again in a minute."
        )


def _to_row(triage: Triage) -> dict[str, object]:
    """The values to save, in the order of COLUMNS."""
    data = triage.model_dump(mode="json")
    for column in JSON_COLUMNS:
        if data[column] is not None:
            data[column] = json.dumps(data[column], ensure_ascii=False)
    return {column: data[column] for column in COLUMNS}


def _to_triage(row: sqlite3.Row) -> Triage:
    data = {column: row[column] for column in COLUMNS}
    for column in JSON_COLUMNS:
        if data[column] is not None:
            data[column] = json.loads(data[column])
    return Triage.model_validate(data)

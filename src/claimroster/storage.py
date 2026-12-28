"""Open only the project's local database and establish one command transaction."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .validation import LedgerError

_APP_ID = 0x524C4447  # RLDG
_VERSION = 1

_SCHEMA = (
    """CREATE TABLE tasks (
        id TEXT PRIMARY KEY NOT NULL,
        title TEXT NOT NULL,
        resource TEXT,
        state TEXT NOT NULL CHECK(state IN ('pending','active','blocked','completed','cancelled')),
        note TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )""",
    """CREATE TABLE leases (
        claim_id TEXT PRIMARY KEY NOT NULL,
        task_id TEXT NOT NULL REFERENCES tasks(id),
        resource TEXT NOT NULL,
        agent TEXT NOT NULL,
        acquired_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL,
        ended_at INTEGER,
        outcome TEXT CHECK(outcome IN ('released','expired','completed','blocked')),
        CHECK((ended_at IS NULL) = (outcome IS NULL))
    )""",
    "CREATE UNIQUE INDEX one_resource ON leases(resource) WHERE ended_at IS NULL",
    "CREATE UNIQUE INDEX one_task ON leases(task_id) WHERE ended_at IS NULL",
    """CREATE TABLE events (
        id INTEGER PRIMARY KEY,
        type TEXT NOT NULL,
        recorded_at INTEGER NOT NULL,
        task_id TEXT NOT NULL REFERENCES tasks(id),
        resource TEXT,
        claim_id TEXT REFERENCES leases(claim_id),
        message TEXT,
        expires_at INTEGER
    )""",
    """CREATE TABLE evidence (
        event_id INTEGER PRIMARY KEY REFERENCES events(id),
        text TEXT NOT NULL
    )""",
)
_REQUIRED = {"tasks", "leases", "events", "evidence", "one_resource", "one_task"}


def _checked_row(cursor, values):
    """SQLite affinity alone cannot guarantee valid text and integer timestamps."""
    for column, value in zip(cursor.description, values):
        if value is None:
            continue
        if not isinstance(value, (str, int)) or (
            column[0].endswith("_at") and not isinstance(value, int)
        ):
            raise LedgerError("storage", "Unexpected database value. Check ledger integrity.")
    return sqlite3.Row(cursor, values)


def _prepare(db: sqlite3.Connection, initialize: bool) -> bool:
    app = db.execute("PRAGMA application_id").fetchone()[0]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    names = {row[0] for row in db.execute("SELECT name FROM sqlite_master")}
    if initialize and (app, version) == (0, 0) and not names:
        # executescript would implicitly commit the reservation.
        for statement in _SCHEMA:
            db.execute(statement)
        db.execute(f"PRAGMA application_id = {_APP_ID}")
        db.execute(f"PRAGMA user_version = {_VERSION}")
        return True
    if (app, version) != (_APP_ID, _VERSION) or not _REQUIRED.issubset(names):
        raise LedgerError("storage", "Unrecognized or incomplete database. Check the project and backup.")
    return False


@contextmanager
def transaction(project: Path, initialize: bool, timeout: float):
    """Reserve the writer slot before observing time. Never create on a normal read."""
    try:
        if not project.is_dir():
            raise LedgerError("not_found", "Choose an existing project directory with --project.")
        folder = project / ".relay-ledger"
        path = folder / "ledger.sqlite3"
        if folder.is_symlink() or path.is_symlink():
            raise LedgerError("storage", "The state directory and database must not be symbolic links.")
        if initialize:
            folder.mkdir(mode=0o700, exist_ok=True)
        elif not path.exists():
            raise LedgerError("not_found", "No ledger here. Check --project or run init first.")

        mode = "rwc" if initialize else "rw"
        uri = path.absolute().as_uri() + "?mode=" + mode
        with closing(sqlite3.connect(uri, uri=True, timeout=timeout, isolation_level=None)) as db:
            db.row_factory = _checked_row
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA trusted_schema = OFF")
            db.execute("BEGIN IMMEDIATE")
            created = _prepare(db, initialize)
            yield db, created
            db.commit()
            # Closing rolls back any uncommitted changes if an exception escapes.
    except sqlite3.OperationalError as exc:
        if (getattr(exc, "sqlite_errorcode", 0) & 255) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise LedgerError("storage", "Ledger is busy. Retry after the other writer finishes.") from exc
        raise LedgerError("storage", "Cannot use the database. Check access, schema and disk space.") from exc
    except (sqlite3.Error, OSError, OverflowError, UnicodeError) as exc:
        raise LedgerError("storage", "Ledger storage error. Check permissions and database integrity.") from exc

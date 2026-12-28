"""One synchronous transaction per operation, with an injectable millisecond clock."""

import secrets
import sqlite3
import time
from pathlib import Path

from .storage import transaction
from .validation import LedgerError, claim_key, label, note, positive, public, timestamp

_EVENT_QUERY = """
    SELECT e.id, e.type, e.recorded_at, e.task_id, e.resource, e.claim_id,
           l.agent, e.message, e.expires_at, v.text AS evidence
    FROM events e LEFT JOIN leases l ON e.claim_id = l.claim_id
                  LEFT JOIN evidence v ON e.id = v.event_id
"""


def utc_ms() -> int:
    return time.time_ns() // 1_000_000


def run(project: Path, command: str, *, clock=utc_ms, timeout=5.0, **options) -> dict:
    """The CLI and tests share this dispatch and transaction boundary."""
    with transaction(Path(project), command == "init", timeout) as (db, created):
        session = _Session(db, clock())
        try:
            session.expire()
        except LedgerError as exc:
            raise LedgerError("storage", "Inconsistent expiry data. Check ledger integrity.") from exc
        if command == "init":
            return {"created": created}
        db.execute("SAVEPOINT request")
        try:
            return session.dispatch(command, options)
        except LedgerError as exc:
            if exc.code != "storage":
                # Only a rejected request may preserve a fully successful sweep.
                db.execute("ROLLBACK TO request")
                db.commit()
            raise


class _Session:
    def __init__(self, db: sqlite3.Connection, now: int):
        self.db = db
        self.now = now

    def dispatch(self, command: str, options: dict) -> dict:
        if command in ("heartbeat", "update", "release", "block", "complete"):
            return self.change_lease(command, **options)
        if command in ("cancel", "unblock"):
            return self.change_task(command, **options)
        if command == "claim":
            return self.claim(**options)
        if command == "task add":
            return self.add(**options)
        if command in ("events", "status"):
            return self.snapshot(command, **options)
        raise LedgerError("invalid", "Unknown operation.")

    def task(self, task_id: str) -> sqlite3.Row:
        row = self.db.execute("SELECT * FROM tasks WHERE id=?", (label(task_id, "task ID"),)).fetchone()
        if row is None:
            raise LedgerError("not_found", f"Task {task_id} does not exist.")
        return row

    def lease(self, key: str) -> sqlite3.Row:
        row = self.db.execute("SELECT * FROM leases WHERE claim_id=?", (claim_key(key),)).fetchone()
        if row is None or row["ended_at"] is not None:
            raise LedgerError("stale", "Unknown or closed claim. Check status and acquire a new lease.")
        return row

    def set_task(self, task_id, state, message):
        self.db.execute(
            "UPDATE tasks SET state=?, note=?, updated_at=? WHERE id=?",
            (state, message, self.now, task_id),
        )

    def record(self, kind, task_id, *, lease=None, message=None, evidence=None):
        task = self.task(task_id)
        event_id = self.db.execute(
            """INSERT INTO events(type, recorded_at, task_id, resource, claim_id, message, expires_at)
               VALUES (?,?,?,?,?,?,?)""",
            (kind, self.now, task_id, task["resource"], lease["claim_id"] if lease else None,
             message, lease["expires_at"] if lease else None),
        ).lastrowid
        if evidence is not None:
            self.db.execute("INSERT INTO evidence(event_id,text) VALUES (?,?)", (event_id, evidence))
        event = self.db.execute(_EVENT_QUERY + " WHERE e.id=?", (event_id,)).fetchone()
        return {"task": public(task), "lease": public(lease) if lease else None, "event": public(event)}

    def add(self, id, title, resource=None):
        task_id = label(id, "task ID")
        title = note(title, "title", 200)
        if resource is not None:
            resource = label(resource, "resource")
        if self.db.execute("SELECT 1 FROM tasks WHERE id=?", (task_id,)).fetchone():
            raise LedgerError("conflict", f"Task {task_id} already exists.")
        self.db.execute(
            """INSERT INTO tasks(id, title, resource, state, created_at, updated_at)
               VALUES (?,?,?,'pending',?,?)""",
            (task_id, title, resource, self.now, self.now),
        )
        return self.record("task_added", task_id, message=title)

    def claim(self, task, agent, resource=None, ttl=600):
        agent = label(agent, "agent")
        deadline = self.now + 1000 * positive(ttl, "TTL", 86400)
        item = self.task(task)
        if resource is None:
            resource = item["resource"]
            if resource is None:
                raise LedgerError("invalid", "Provide --resource for this task's first claim.")
        resource = label(resource, "resource")
        if item["resource"] not in (None, resource):
            raise LedgerError("conflict", f"Task {task} is bound to {item['resource']}.")
        owner = self.db.execute(
            "SELECT * FROM leases WHERE resource=? AND ended_at IS NULL", (resource,)
        ).fetchone()
        if owner:
            raise LedgerError(
                "conflict",
                f"{resource} is held by {owner['agent']} for {owner['task_id']} "
                f"until {timestamp(owner['expires_at'])}. Check status before retrying.",
            )
        if item["state"] != "pending":
            raise LedgerError("conflict", f"Task {task} is {item['state']}. Only pending tasks can be claimed.")
        key = secrets.token_hex(16)
        self.db.execute(
            """INSERT INTO leases(claim_id,task_id,resource,agent,acquired_at,expires_at)
               VALUES (?,?,?,?,?,?)""", (key, task, resource, agent, self.now, deadline)
        )
        self.db.execute("UPDATE tasks SET resource=? WHERE id=?", (resource, task))
        self.set_task(task, "active", None)
        return self.record("claimed", task, lease=self.lease(key))

    def expire(self):
        due = self.db.execute(
            """SELECT * FROM leases WHERE ended_at IS NULL AND expires_at <= ?
               ORDER BY expires_at, claim_id""", (self.now,)
        ).fetchall()
        for row in due:
            self.close(row, "expired", "pending", "Lease expired")

    def close(self, lease, outcome, state, message=None, evidence=None):
        end = lease["expires_at"] if outcome == "expired" else self.now
        self.db.execute(
            "UPDATE leases SET ended_at=?, outcome=? WHERE claim_id=? AND ended_at IS NULL",
            (end, outcome, lease["claim_id"]),
        )
        closed = dict(lease, ended_at=end, outcome=outcome)
        self.set_task(lease["task_id"], state, message)
        return self.record(outcome, lease["task_id"], lease=closed, message=message, evidence=evidence)

    def change_lease(self, command, claim_id, *, ttl=600, message=None, reason=None, evidence=None):
        lease = self.lease(claim_id)
        task = lease["task_id"]
        if command == "heartbeat":
            deadline = self.now + 1000 * positive(ttl, "TTL", 86400)
            self.db.execute("UPDATE leases SET expires_at=? WHERE claim_id=?", (deadline, claim_id))
            self.set_task(task, "active", self.task(task)["note"])
            return self.record("renewed", task, lease=self.lease(claim_id))
        if command == "update":
            message = note(message, "message")
            self.set_task(task, "active", message)
            return self.record("updated", task, lease=lease, message=message)
        if command == "complete":
            if evidence is not None:
                evidence = note(evidence, "evidence", 4096)
            return self.close(lease, "completed", "completed", evidence=evidence)
        reason = note(reason, "reason")
        if command == "block":
            return self.close(lease, "blocked", "blocked", reason)
        return self.close(lease, "released", "pending", reason)

    def change_task(self, command, task, reason=None):
        state = self.task(task)["state"]
        if command == "cancel" and state in ("pending", "blocked"):
            reason = note(reason, "reason")
            self.set_task(task, "cancelled", reason)
            return self.record("cancelled", task, message=reason)
        if command == "unblock" and state == "blocked":
            self.set_task(task, "pending", None)
            return self.record("unblocked", task)
        raise LedgerError("conflict", f"Cannot {command} a task that is {state}.")

    def snapshot(self, command, limit=None):
        if limit is None:
            limit = 10 if command == "status" else 30
        limit = positive(limit, "limit", 1000)
        events = self.db.execute(_EVENT_QUERY + " ORDER BY e.id DESC LIMIT ?", (limit,))
        result = {"as_of": timestamp(self.now), "events": [public(e) for e in events]}
        if command == "status":
            tasks = self.db.execute("SELECT * FROM tasks ORDER BY id")
            leases = self.db.execute("SELECT * FROM leases WHERE ended_at IS NULL ORDER BY resource")
            evidence = self.db.execute(
                """SELECT v.event_id, e.task_id, e.claim_id, e.recorded_at, v.text
                   FROM evidence v JOIN events e ON e.id=v.event_id ORDER BY v.event_id DESC"""
            )
            result.update(tasks=[public(t) for t in tasks], leases=[public(l) for l in leases],
                          evidence=[public(v) for v in evidence])
        return result

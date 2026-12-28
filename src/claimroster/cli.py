"""Argument parsing and two views of the same ledger result."""

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .ledger import run
from .validation import LedgerError

NOTICE = "Advisory only. Clients must share one local database. No editor or file is locked."


class Parser(argparse.ArgumentParser):
    def __init__(self, **options):
        super().__init__(allow_abbrev=False, argument_default=argparse.SUPPRESS, **options)
        self.add_argument("--project", metavar="DIR", help="existing project directory (default: current)")
        self.add_argument("--json", action="store_true", help="emit one versioned JSON object")

    def error(self, message):
        raise LedgerError("invalid", message)


def parser() -> Parser:
    root = Parser(prog="claimroster", description="Coordinate local tasks and resource leases.", epilog=NOTICE)
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = root.add_subparsers(required=True, metavar="COMMAND")

    def command(name, help_text, group=commands):
        sub = group.add_parser(name, help=help_text, description=help_text, epilog=NOTICE)
        sub.set_defaults(command=name)
        return sub

    command("init", "Create a ledger or check an existing one.")
    task = command("task", "Register a task.")
    add = command("add", "Register a pending task.", task.add_subparsers(required=True))
    add.set_defaults(command="task add")
    add.add_argument("--id", required=True, help="unique task label")
    add.add_argument("--title", required=True)
    add.add_argument("--resource", help="optional resource to bind now")

    claim = command("claim", "Reserve a resource for one pending task.")
    claim.add_argument("--task", required=True)
    claim.add_argument("--agent", required=True, help="display label only")
    claim.add_argument("--resource", help="required unless the task is already bound")

    heartbeat = command("heartbeat", "Reset the lease deadline from now.")
    for sub in (claim, heartbeat):
        sub.add_argument("--ttl", metavar="SECONDS", help="1 through 86400 (default 600)")

    update = command("update", "Post a note without renewing.")
    update.add_argument("--message", required=True)
    release = command("release", "Return the task to pending and free the resource.")
    block = command("block", "Pause the task and free the resource.")
    complete = command("complete", "Finish the task and free the resource atomically.")
    complete.add_argument("--evidence", help="reported checks and outcomes (never executed)")
    for sub in (heartbeat, update, release, block, complete):
        sub.add_argument("--claim-id", required=True, help="ID returned by claim")

    unblock = command("unblock", "Move a blocked task back to pending.")
    cancel = command("cancel", "Cancel pending or blocked work.")
    for sub in (unblock, cancel):
        sub.add_argument("--task", required=True)
    for sub in (release, block, cancel):
        sub.add_argument("--reason", required=True)

    for name, description, default in (
        ("status", "Show all tasks, active leases, evidence and recent events.", 10),
        ("events", "Show event history, newest first.", 30),
    ):
        sub = command(name, description)
        sub.add_argument("--limit", help=f"1 through 1000 recent events (default {default})")
    return root


def event_line(event, *, include_evidence=True):
    pieces = [f"#{event['id']}", event["recorded_at"], event["type"], event["task_id"]]
    if event["agent"]:
        pieces.append(f"by {event['agent']}")
    if event["resource"]:
        pieces.append(f"on {event['resource']}")
    if event["type"] == "expired":
        pieces.append(f"| deadline {event['expires_at']}")
    elif event["message"]:
        pieces.append(f"| {event['message']}")
    if include_evidence and event["evidence"]:
        pieces.append(f"| reported evidence: {event['evidence']}")
    return " ".join(pieces)


def lease_line(lease):
    return (
        f"{lease['resource']}  {lease['agent']}  task {lease['task_id']}  "
        f"until {lease['expires_at']}  claim ID {lease['claim_id']}"
    )


def human(result):
    yield NOTICE
    if "created" in result:
        yield "Ledger created." if result["created"] else "Ledger already initialized."
    elif "event" in result:
        yield event_line(result["event"])
        if result["lease"] and result["lease"]["outcome"] is None:
            yield lease_line(result["lease"])
        yield f"Task state: {result['task']['state']}"
    else:
        yield f"As of {result['as_of']}"
        if "tasks" in result:
            yield f"Active leases ({len(result['leases'])})"
            for lease in result["leases"]:
                yield "  " + lease_line(lease)
            yield f"Tasks ({len(result['tasks'])})"
            for task in result["tasks"]:
                extra = f" | {task['note']}" if task["note"] else ""
                yield (f"  {task['state']:<9}  {task['id']}  [{task['resource'] or 'unbound'}] "
                       f"{task['title']}{extra}")
            yield f"Reported evidence ({len(result['evidence'])})"
            for item in result["evidence"]:
                yield f"  #{item['event_id']} {item['task_id']} | {item['text']}"
        yield f"Recent events ({len(result['events'])})"
        for event in result["events"]:
            yield "  " + event_line(event, include_evidence="evidence" not in result)


def print_line(value, stream):
    # Protect terminal output even if an argument or a stored string was tampered with.
    safe = "".join(c if c.isprintable() else ascii(c)[1:-1] for c in value)
    encoding = stream.encoding or "utf-8"
    print(safe.encode(encoding, "backslashreplace").decode(encoding), file=stream)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    use_json = "--json" in argv
    command = None
    try:
        args = vars(parser().parse_args(argv))
        args.pop("json", None)
        command = args.pop("command")
        project = args.pop("project", os.environ.get("RELAY_LEDGER_PROJECT", "."))
        if not project:
            raise LedgerError("invalid", "Project directory cannot be empty.")
        data = run(Path(project), command, **args)
        if use_json:
            print(json.dumps({"version": 1, "ok": True, "command": command, "advisory": True, **data}))
        else:
            for line in human(data):
                print_line(line, sys.stdout)
        return 0
    except LedgerError as exc:
        error = {"code": exc.code, "message": str(exc)}
        if use_json:
            print(json.dumps({"version": 1, "ok": False, "command": command, "error": error}))
        else:
            print_line(f"Error [{exc.code}] {exc}", sys.stderr)
        return exc.exit_code

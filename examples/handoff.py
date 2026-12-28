"""Synthetic example. Every ledger operation starts a fresh CLI process."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "relay.py"


def show(text):
    for line in text.splitlines():
        print(f"[SYNTHETIC] {line}", flush=True)


def demo(project):
    def call(*args, expected=0):
        proc = subprocess.run(
            [sys.executable, str(CLI), "--project", project, *args, "--json"],
            capture_output=True, text=True, timeout=30,
        )
        if proc.returncode != expected:
            raise RuntimeError(f"Unexpected exit {proc.returncode} for {args[0]}")
        data = json.loads(proc.stdout)
        if expected:
            if data["error"]["code"] != "conflict":
                raise RuntimeError("Expected an exclusive resource conflict")
            show(f"Second claimant rejected (exit {expected}). {data['error']['message']}")
        elif "event" in data:
            event = data["event"]
            show(f"#{event['id']}  {event['type']:<11} {event['task_id']}  {event['agent'] or '-'}"
                 f"  {event['message'] or event['evidence'] or ''}".rstrip())
        return data

    show("Two cooperating clients in a fresh temporary ledger. This is sample activity.")
    if not call("init")["created"]:
        raise RuntimeError("Expected a fresh database")
    call("task", "add", "--id", "checkpoint-tests", "--title", "Check exclusive studio ownership",
         "--resource", "studio")
    call("task", "add", "--id", "review", "--title", "Review the handoff", "--resource", "studio")
    a = call("claim", "--task", "checkpoint-tests", "--agent", "agent-a", "--ttl", "600")["lease"]
    call("claim", "--task", "review", "--agent", "agent-b", expected=4)
    call("update", "--claim-id", a["claim_id"], "--message", "Checking current ownership")
    call("heartbeat", "--claim-id", a["claim_id"], "--ttl", "600")
    current = call("status")
    if len(current["leases"]) != 1 or current["leases"][0]["claim_id"] != a["claim_id"]:
        raise RuntimeError("Unexpected owner")
    call("complete", "--claim-id", a["claim_id"], "--evidence",
         "status --json returned one live lease for agent-a after agent-b received exit 4")
    b = call("claim", "--task", "review", "--agent", "agent-b")["lease"]
    call("release", "--claim-id", b["claim_id"], "--reason", "Ready for agent-a to review")
    next_lease = call("claim", "--task", "review", "--agent", "agent-a")["lease"]
    events = call("events", "--limit", "3")["events"]
    if [e["type"] for e in events] != ["claimed", "released", "claimed"]:
        raise RuntimeError("Handoff history did not match")
    call("complete", "--claim-id", next_lease["claim_id"], "--evidence",
         "events --limit 3 --json confirmed claim, release and new claim")
    final = call("status")
    if (final["leases"] or len(final["evidence"]) != 2 or len(final["tasks"]) != 2
            or any(t["state"] != "completed" for t in final["tasks"])):
        raise RuntimeError("Unexpected final state")
    show("PASS | 2 tasks completed, 2 evidence records, 0 active leases. Advisory only.")


if __name__ == "__main__":
    try:
        with tempfile.TemporaryDirectory() as folder:
            demo(folder)
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        show(f"FAIL | {error}")
        raise SystemExit(1)

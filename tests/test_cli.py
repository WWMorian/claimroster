import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing

from tests.support import CLI, ROOT, Project


class CommandLine(Project):
    def test_source_boots_in_isolated_mode_from_outside_checkout(self):
        for command in ("init", "status", "events"):
            proc = subprocess.run(
                [sys.executable, "-I", "-S", str(CLI), "--json", command],
                cwd=self.project, env={k: v for k, v in os.environ.items() if k != "RELAY_LEDGER_PROJECT"},
                capture_output=True, text=True, timeout=30, check=True,
            )
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
        self.assertTrue(self.file.is_file())

    def test_restart_preserves_event_order_lease_and_evidence(self):
        self.assertTrue(self.invoke("init")["created"])
        self.invoke("task", "add", "--id", "qa", "--title", "Test")
        data = self.invoke("claim", "--task", "qa", "--agent", "a", "--resource", "Studio")
        key = data["lease"]["claim_id"]
        self.assertRegex(key, "^[a-f0-9]{32}$")
        self.assertFalse(self.invoke("init")["created"])
        self.assertEqual(self.invoke("status")["leases"], [data["lease"]])
        self.invoke("update", "--claim-id", key, "--message", "Running tests")
        self.invoke("heartbeat", "--claim-id", key, "--ttl", "120")
        self.invoke("complete", "--claim-id", key, "--evidence", "example command returned 0")
        self.invoke("release", "--claim-id", key, "--reason", "again", expected=5)
        status = self.invoke("status")
        self.assertEqual(status["leases"], [])
        self.assertEqual(status["tasks"][0]["state"], "completed")
        self.assertEqual(status["evidence"][0]["text"], "example command returned 0")
        history = self.invoke("events", "--limit", "3")["events"]
        self.assertEqual([e["type"] for e in history], ["completed", "renewed", "updated"])
        self.assertEqual(history, status["events"][:3])

    def test_version_one_fields_and_nulls(self):
        self.invoke("init")
        row = self.invoke("task", "add", "--id", "a", "--title", "Sample")
        self.assertEqual(row["command"], "task add")
        self.assertIsNone(row["lease"])
        self.assertIsNone(row["task"]["resource"])
        self.assertEqual(set(row["task"]), {"id", "title", "note", "resource", "state", "created_at", "updated_at"})
        self.assertEqual(set(row["event"]), {
            "id", "type", "recorded_at", "task_id", "claim_id", "resource", "agent",
            "message", "expires_at", "evidence",
        })
        claim = self.invoke("claim", "--task", "a", "--agent", "helper", "--resource", "qa")
        self.assertEqual(set(claim["lease"]), {
            "task_id", "claim_id", "resource", "agent", "acquired_at", "expires_at", "ended_at", "outcome",
        })
        done = self.invoke("complete", "--claim-id", claim["lease"]["claim_id"], "--evidence", "Test")
        self.assertEqual(done["lease"]["outcome"], "completed")
        status = self.invoke("status")
        self.assertEqual(set(status), {
            "ok", "advisory", "version", "command", "tasks", "leases", "events", "as_of", "evidence",
        })
        self.assertEqual(set(status["evidence"][0]), {"event_id", "task_id", "claim_id", "recorded_at", "text"})

    def test_usage_missing_project_and_unknown_task(self):
        for args in [(), ("task",), ("bad-command",), ("claim", "--task", "x"),
                     ("status", "--unknown"), ("task", "add", "--id", "x", "--titl", "X")]:
            with self.subTest(args=args):
                data = self.invoke(*args, expected=2)
                self.assertIsNone(data["command"])
        self.invoke("init", project=self.project / "missing", expected=3)
        self.invoke("status", expected=3)
        self.assertFalse(self.file.parent.exists())
        self.invoke("init")
        self.invoke("claim", "--agent", "a", "--task", "missing", "--resource", "studio", expected=3)

    def test_invalid_claims_and_duplicates_with_exit_codes(self):
        self.invoke("init")
        self.invoke("task", "add", "--id", "../illegal", "--title", "One", expected=2)
        args = ["task", "add", "--id", "one", "--title", "One", "--resource", "studio"]
        self.invoke(*args)
        self.invoke(*args, expected=4)
        self.invoke("claim", "--task", "one", "--agent", "a", "--ttl", "0", expected=2)
        self.invoke("claim", "--task", "one", "--agent", "a")
        conflict = self.invoke("claim", "--task", "one", "--agent", "a", expected=4)
        self.assertIn("studio", conflict["error"]["message"])
        self.invoke("heartbeat", "--claim-id", "xyz", expected=2)
        self.invoke("heartbeat", "--claim-id", "0" * 32, expected=5)
        self.assertEqual(len(self.invoke("status")["events"]), 2)

    def test_block_unblock_and_cancel_from_the_cli(self):
        self.invoke("init")
        self.invoke("task", "add", "--id", "b", "--title", "Demo", "--resource", "queue")
        key = self.invoke("claim", "--task", "b", "--agent", "a")["lease"]["claim_id"]
        self.invoke("block", "--claim-id", key, "--reason", "Missing input")
        self.assertEqual(self.invoke("status")["tasks"][0]["note"], "Missing input")
        self.invoke("unblock", "--task", "b")
        self.invoke("cancel", "--task", "b", "--reason", "No longer needed")
        self.assertEqual(self.invoke("status")["tasks"][0]["state"], "cancelled")

    def test_environment_path_and_explicit_precedence(self):
        other = self.project / "path #1 % space"
        other.mkdir()
        env = dict(os.environ, RELAY_LEDGER_PROJECT=str(other))
        for args in [["init"], ["init", "--project", str(self.project)]]:
            proc = subprocess.run(
                [sys.executable, str(CLI), "--json", *args], env=env,
                capture_output=True, text=True, timeout=30, check=True,
            )
            self.assertTrue(json.loads(proc.stdout)["created"])
        self.assertTrue(self.file.is_file())
        self.assertTrue((other / ".relay-ledger" / "ledger.sqlite3").is_file())

    def test_text_is_inert_and_unicode_round_trips(self):
        self.go("init")
        self.add()
        key = self.invoke("claim", "--task", "t", "--agent", "a")["lease"]["claim_id"]
        marker = self.project / "marker"
        text = f"echo sample > {marker} | $(never) '); DROP TABLE tasks; -- æøå"
        self.invoke("update", "--claim-id", key, "--message", text)
        self.invoke("complete", "--claim-id", key, "--evidence", text)
        data = self.invoke("status")
        self.assertEqual(data["events"][1]["message"], text)
        self.assertEqual(data["evidence"][0]["text"], text)
        self.assertEqual(len(data["tasks"]), 1)
        self.assertFalse(marker.exists())

    def test_terminal_escapes_tampered_content_and_validation_errors(self):
        self.go("init")
        self.add()
        unsafe = "test\x1b[2J\nspoofed"
        with closing(sqlite3.connect(self.file, isolation_level=None)) as db:
            db.execute("UPDATE tasks SET title=?", (unsafe,))
        for args, code in [(["status"], 0), (["status", unsafe], 2)]:
            proc = subprocess.run(
                [sys.executable, str(CLI), "--project", str(self.project), *args],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc.returncode, code)
            output = proc.stderr if code else proc.stdout
            self.assertNotIn("\x1b", output)
            self.assertNotIn("\nspoofed", output)
            self.assertIn("Advisory only" if not code else "Error [invalid]", output)

    def test_synthetic_demo(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "examples" / "handoff.py")], cwd=self.project,
            capture_output=True, text=True, timeout=90, check=True,
        )
        self.assertIn("PASS | 2 tasks completed", proc.stdout)
        self.assertTrue(all(line.startswith("[SYNTHETIC] ") for line in proc.stdout.splitlines()))
        self.assertFalse(self.file.exists())

    def test_expired_claim_cannot_operate_on_new_task_in_fresh_processes(self):
        # Seed the abandoned lease at the Unix epoch. Real CLI processes recover it
        # without sleeping or giving clients a clock override.
        self.now = 0
        self.go("init")
        self.add("previous")
        self.add("next")
        old = self.claim("previous", ttl=1)
        new = self.invoke("claim", "--task", "next", "--agent", "worker")["lease"]
        self.assertNotEqual(old, new["claim_id"])
        self.invoke("heartbeat", "--claim-id", old, expected=5)
        self.invoke("complete", "--claim-id", old, "--evidence", "late", expected=5)
        self.invoke("release", "--claim-id", old, "--reason", "late", expected=5)
        state = self.invoke("status")
        self.assertEqual(state["leases"], [new])
        self.assertFalse(state["evidence"])
        self.assertEqual({t["id"]: t["state"] for t in state["tasks"]},
                         {"previous": "pending", "next": "active"})
        self.assertEqual([e["type"] for e in state["events"][:2]], ["claimed", "expired"])
        self.assertEqual(state["events"][1]["claim_id"], old)

    def test_human_status_shows_owner_block_reason_and_evidence_once(self):
        self.invoke("init")
        for task in ("active", "waiting", "checked"):
            self.invoke("task", "add", "--id", task, "--title", "Test", "--resource", task)

        def take(task):
            return self.invoke("claim", "--task", task, "--agent", "person")["lease"]["claim_id"]

        live = take("active")
        self.invoke("block", "--claim-id", take("waiting"), "--reason", "Missing device")
        self.invoke("complete", "--claim-id", take("checked"), "--evidence", "example outcome")
        status = subprocess.run(
            [sys.executable, str(CLI), "--project", str(self.project), "status"],
            capture_output=True, text=True, timeout=30, check=True,
        ).stdout
        for expected in [live, "person", "blocked", "Missing device", "Recent events", "Advisory only"]:
            self.assertIn(expected, status)
        self.assertEqual(status.count("example outcome"), 1)

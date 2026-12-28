import sqlite3
from contextlib import closing

from tests.support import Project


class Lifecycle(Project):
    def setUp(self):
        super().setUp()
        self.go("init")
        self.add()

    def test_expiry_boundary_and_sweep_on_rejected_completion(self):
        claim = self.claim(ttl=1)
        self.now += 999
        self.go("update", claim_id=claim, message="Still here")
        self.now += 1
        self.rejected("stale", "complete", claim_id=claim, evidence="too late")
        # Inspect directly so a second sweep cannot hide a rolled-back first sweep.
        with closing(sqlite3.connect(self.file)) as db:
            self.assertEqual(db.execute("SELECT ended_at,outcome FROM leases").fetchone(),
                             (self.now, "expired"))
            self.assertEqual(db.execute("SELECT type FROM events ORDER BY id DESC").fetchone(),
                             ("expired",))
        result = self.go("status")
        self.assertEqual(result["evidence"], [])
        self.assertEqual(result["leases"], [])
        self.assertEqual(result["tasks"][0]["state"], "pending")
        self.assertEqual([e["type"] for e in result["events"]].count("expired"), 1)

    def test_old_id_never_controls_replacement_with_same_label(self):
        old = self.claim(ttl=1)
        self.now += 1000
        new = self.claim()
        self.assertNotEqual(old, new)
        before = self.go("status")
        for command, options in [
            ("heartbeat", {}), ("complete", {"evidence": "stale"}),
            ("update", {"message": "stale"}), ("release", {"reason": "stale"}),
            ("block", {"reason": "stale"}),
        ]:
            with self.subTest(command=command):
                self.rejected("stale", command, claim_id=old, **options)
        self.assertEqual(before, self.go("status"))
        self.assertEqual(before["leases"][0]["claim_id"], new)
        self.assertEqual([e["type"] for e in before["events"]][:3], ["claimed", "expired", "claimed"])

    def test_late_sweep_preserves_deadlines_and_historical_agent(self):
        a = self.claim(ttl=10)
        self.add("b", "other")
        b = self.claim("b", agent="other", ttl=3)
        self.now += 20_000
        recent = self.go("events", limit=2)["events"]
        self.assertEqual([e["claim_id"] for e in recent], [a, b])
        self.assertEqual([e["agent"] for e in recent], ["worker", "other"])
        self.assertLess(recent[0]["expires_at"], recent[0]["recorded_at"])
        with closing(sqlite3.connect(self.file)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM leases WHERE ended_at=expires_at").fetchone()[0], 2)

    def test_renew_from_now_keeps_old_event_deadline_and_progress(self):
        key = self.claim(ttl=3)
        self.now += 2500
        self.go("update", claim_id=key, message="One test left")
        renewed = self.go("heartbeat", claim_id=key, ttl=10)
        self.assertEqual(renewed["lease"]["expires_at"], "2023-11-14T22:13:32.500Z")
        self.assertEqual(renewed["task"]["note"], "One test left")
        self.now += 9999
        records = self.go("status")
        self.assertEqual(records["leases"][0]["claim_id"], key)
        self.assertEqual(records["events"][2]["expires_at"], "2023-11-14T22:13:23.000Z")
        self.now += 1
        self.rejected("stale", "heartbeat", claim_id=key)

    def test_shorter_renewal_can_reduce_deadline(self):
        key = self.claim(ttl=86400)
        self.go("heartbeat", claim_id=key, ttl=1)
        self.now += 1000
        self.assertFalse(self.go("status")["leases"])

    def test_clock_reversal_does_not_revive_closed_claim(self):
        old = self.claim(ttl=1)
        self.now += 2000
        self.go("events")
        self.now -= 1500
        self.rejected("stale", "heartbeat", claim_id=old)

    def test_conflict_for_normalized_resource_and_repeat_claim(self):
        self.claim()
        self.add("u", None)
        before = self.go("status")
        for task, agent in [("t", "worker"), ("t", "other"), ("u", "other")]:
            message = self.rejected("conflict", "claim", task=task, resource="  STuDio  ", agent=agent)
            self.assertIn("worker", message)
        self.assertEqual(before, self.go("status"))

    def test_first_claim_binds_unbound_task_and_resource_cannot_change(self):
        self.add("u", None)
        self.rejected("invalid", "claim", task="u", agent="a")
        key = self.claim("u", resource=" QA ")
        self.rejected("conflict", "claim", task="u", agent="b", resource="another")
        self.go("release", claim_id=key, reason="handoff")
        self.rejected("conflict", "claim", task="u", agent="a", resource="studio")
        self.assertEqual(self.go("claim", task="u", agent="b")["task"]["resource"], "qa")

    def test_release_handoff_then_completion_and_durable_evidence(self):
        a = self.claim()
        ended = self.go("release", claim_id=a, reason="next person")
        self.assertEqual(ended["task"]["state"], "pending")
        self.assertEqual(ended["lease"]["outcome"], "released")
        self.rejected("stale", "release", claim_id=a, reason="duplicate")
        b = self.claim(agent="b")
        result = self.go("complete", claim_id=b, evidence="check --demo, exit 0")
        self.assertEqual(result["task"]["state"], "completed")
        self.assertEqual(result["lease"]["outcome"], "completed")
        self.rejected("stale", "complete", claim_id=b)
        self.rejected("stale", "release", claim_id=b, reason="again")
        self.rejected("conflict", "claim", task="t", agent="a")
        self.rejected("conflict", "cancel", task="t", reason="late")
        self.add("u")
        self.claim("u")
        state = self.go("status", limit=1)
        self.assertEqual(len(state["events"]), 1)
        self.assertEqual(len(state["evidence"]), 1)
        self.assertEqual(state["evidence"][0]["event_id"], result["event"]["id"])
        self.assertEqual(state["evidence"][0]["text"], result["event"]["evidence"])

    def test_no_evidence_is_never_an_inferred_pass(self):
        response = self.go("complete", claim_id=self.claim())
        self.assertIsNone(response["event"]["evidence"])
        self.assertFalse(self.go("status")["evidence"])

    def test_block_frees_resource_and_unblock_requires_new_claim(self):
        key = self.claim()
        self.rejected("conflict", "cancel", task="t", reason="cannot cancel active")
        self.go("block", claim_id=key, reason="waiting on review")
        self.rejected("stale", "heartbeat", claim_id=key)
        self.rejected("conflict", "claim", task="t", agent="same")
        self.assertEqual(self.go("status")["tasks"][0]["note"], "waiting on review")
        self.add("u")
        other = self.claim("u")
        self.go("unblock", task="t")
        self.rejected("conflict", "unblock", task="t")
        self.rejected("conflict", "claim", task="t", agent="same")
        self.go("release", claim_id=other, reason="done")
        self.assertNotEqual(key, self.claim())

    def test_cancellation_is_terminal_from_pending_and_blocked(self):
        self.add("u")
        self.go("block", claim_id=self.claim("u"), reason="waiting")
        for task in ("t", "u"):
            result = self.go("cancel", task=task, reason="out of scope")
            self.assertEqual(result["task"]["state"], "cancelled")
            self.rejected("conflict", "cancel", task=task, reason="again")
            self.rejected("conflict", "unblock", task=task)
            self.rejected("conflict", "claim", task=task, agent="b")

    def test_invalid_ttl_and_limits_never_change_state(self):
        before = self.go("status")
        bad = (0, -1, "1.5", "+3", " 2", "٣", "9" * 5000, 86401, True)
        for value in bad:
            self.rejected("invalid", "claim", task="t", agent="a", ttl=value)
        for value in (*bad, 1001):
            self.rejected("invalid", "events", limit=value)
        self.assertEqual(self.go("status"), before)
        key = self.claim()
        before = self.go("status")
        for value in bad:
            self.rejected("invalid", "heartbeat", claim_id=key, ttl=value)
        self.assertEqual(self.go("status"), before)

    def test_invalid_fields_and_ids(self):
        for value in ("", "a" * 65, "a b", "Æ", "-option", "../file", "tab\t"):
            self.rejected("invalid", "task add", id=value, title="Example")
            self.rejected("invalid", "claim", task="t", agent=value)
            self.rejected("invalid", "claim", task="t", resource=value, agent="worker")
        for value in (" ", "x" * 201, "\x1b[2J", "one\ntwo", "right\u202eleft"):
            self.rejected("invalid", "task add", id="u", title=value)
        self.rejected("invalid", "release", claim_id="bad", reason="no")
        self.rejected("stale", "complete", claim_id="0" * 32)
        key = self.claim()
        self.rejected("invalid", "update", claim_id=key, message="x" * 1001)
        self.rejected("invalid", "complete", claim_id=key, evidence="x" * 4097)
        self.rejected("invalid", "release", claim_id=key, reason=" ")
        self.assertEqual(self.go("status")["leases"][0]["claim_id"], key)

"""Synchronize independent, freshly spawned CLI processes without timing sleeps."""

import io
import json
import multiprocessing
from contextlib import redirect_stdout

from tests.support import Project
from claimroster.cli import main


def contender(project, barrier, results, args):
    output = io.StringIO()
    barrier.wait(timeout=30)
    with redirect_stdout(output):
        code = main(["--project", project, "--json", *args])
    results.put((code, json.loads(output.getvalue())))


class Races(Project):
    def race(self, *commands):
        ctx = multiprocessing.get_context("spawn")
        barrier = ctx.Barrier(len(commands) + 1)
        results = ctx.Queue()
        workers = [ctx.Process(target=contender, args=(str(self.project), barrier, results, cmd))
                   for cmd in commands]
        try:
            for worker in workers:
                worker.start()
            barrier.wait(timeout=30)
            answers = [results.get(timeout=30) for _ in workers]
            for worker in workers:
                worker.join(timeout=30)
                self.assertEqual(worker.exitcode, 0)
            return sorted(answers, key=lambda answer: answer[0])
        finally:
            for worker in workers:
                if worker.is_alive():
                    worker.terminate()
                    worker.join(timeout=5)
            results.close()

    def prepare(self):
        self.go("init")
        self.add("a", None)
        self.add("b", None)

    def test_only_one_winner_for_normalized_resource(self):
        self.prepare()
        winner, loser = self.race(
            ["claim", "--task", "a", "--agent", "a", "--resource", " Studio "],
            ["claim", "--task", "b", "--agent", "b", "--resource", "STUDIO"],
        )
        self.assertEqual((winner[0], loser[0]), (0, 4))
        self.assertEqual(loser[1]["error"]["code"], "conflict")
        state = self.invoke("status")
        self.assertEqual(state["leases"], [winner[1]["lease"]])
        self.assertEqual([e["type"] for e in state["events"]].count("claimed"), 1)
        self.assertCountEqual([t["state"] for t in state["tasks"]], ["active", "pending"])

    def test_independent_resources_both_succeed(self):
        self.prepare()
        answers = self.race(
            ["claim", "--task", "a", "--agent", "a", "--resource", "studio"],
            ["claim", "--task", "b", "--agent", "b", "--resource", "tests"],
        )
        self.assertEqual([code for code, _ in answers], [0, 0])
        state = self.invoke("status")
        self.assertEqual([l["resource"] for l in state["leases"]], ["studio", "tests"])

    def test_same_task_cannot_take_two_different_resources(self):
        self.prepare()
        answers = self.race(
            ["claim", "--task", "a", "--agent", "a", "--resource", "studio"],
            ["claim", "--task", "a", "--agent", "a", "--resource", "tests"],
        )
        self.assertEqual([code for code, _ in answers], [0, 4])
        self.assertEqual(len(self.invoke("status")["leases"]), 1)

    def test_one_terminal_change_per_claim(self):
        self.prepare()
        key = self.invoke("claim", "--task", "a", "--agent", "a", "--resource", "test")["lease"]["claim_id"]
        good, stale = self.race(
            ["release", "--claim-id", key, "--reason", "handoff"],
            ["complete", "--claim-id", key, "--evidence", "example result"],
        )
        self.assertEqual((good[0], stale[0]), (0, 5))
        self.assertEqual(stale[1]["error"]["code"], "stale")
        state = self.invoke("status")
        self.assertFalse(state["leases"])
        self.assertEqual(len(state["events"]), 4)
        self.assertEqual(state["events"][0], good[1]["event"])
        self.assertEqual(bool(state["evidence"]), good[1]["command"] == "complete")

    def test_concurrent_initialization(self):
        answers = self.race(["init"], ["init"])
        self.assertEqual([code for code, _ in answers], [0, 0])
        self.assertCountEqual([result["created"] for _, result in answers], [True, False])
        self.assertEqual(self.invoke("status")["tasks"], [])

"""Small test fixtures. Each test owns a separate disposable project."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "relay.py"
sys.path.insert(0, str(ROOT / "src"))

from claimroster.ledger import run
from claimroster.validation import LedgerError


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.file = self.project / ".relay-ledger" / "ledger.sqlite3"
        self.now = 1_700_000_000_000

    def go(self, command, **options):
        return run(self.project, command, clock=lambda: self.now, **options)

    def rejected(self, code, command, **options):
        with self.assertRaises(LedgerError) as caught:
            self.go(command, **options)
        self.assertEqual(caught.exception.code, code)
        return str(caught.exception)

    def add(self, task="t", resource="studio"):
        return self.go("task add", id=task, title=f"Work on {task}", resource=resource)

    def claim(self, task="t", agent="worker", **options):
        return self.go("claim", task=task, agent=agent, **options)["lease"]["claim_id"]

    def invoke(self, *args, expected=0, project=None):
        path = self.project if project is None else project
        proc = subprocess.run(
            [sys.executable, str(CLI), "--project", str(path), *args, "--json"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, expected, (proc.stderr, proc.stdout))
        self.assertEqual(proc.stderr, "")
        data = json.loads(proc.stdout)
        self.assertEqual(data["version"], 1)
        self.assertIs(data["ok"], expected == 0)
        if expected:
            self.assertEqual(LedgerError.CODES[data["error"]["code"]], expected)
        else:
            self.assertIs(data["advisory"], True)
        return data

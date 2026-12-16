"""The campaign loop is the coordinator: it prepares the lists, batches, dispatches and stops.

The loop must stop for honest reasons only. A dry run launches nothing; a run with no readback
ticks nothing; repeated deferral stops the loop instead of re-dispatching the same unanswerable
batch until the budget is gone.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from streatham import coverage as C
from streatham import properties as P
from streatham.campaign import ensure_lists, ensure_statement, run as campaign
from streatham.errors import ValidationError
from streatham.orchestrator import Orchestrator

from tests.helpers import engagement

REPO = Path(__file__).resolve().parents[1]
BATCH_LINE = re.compile(r"^([ABC]): \[(\w+)\] ([A-Z]+-\d+) — (.+?)(?:\s+\(path: .*)?$")


def _orch(tmp: Path) -> Orchestrator:
    target = tmp / "target"
    (target / "api").mkdir(parents=True)
    (target / "api" / "orders.py").write_text(
        "def get_order(order_id):\n    return db.get(order_id)\n", encoding="utf-8"
    )
    (target / "api" / "auth.py").write_text(
        "def login(email):\n    return sign_session(email)\n", encoding="utf-8"
    )
    (target / "README.md").write_text(
        "# shop\n\nThe server must never return an order that belongs to another user.\n",
        encoding="utf-8",
    )
    eng = engagement(agents=["web2.authz"], metadata={"target_root": str(target)})
    return Orchestrator(eng, home=REPO, state_root=tmp / "state")


def _echo_runner(verdict: str = "audited", reason: str = ""):
    def runner(command, **kwargs):
        prompt = command[-1]
        rows = []
        for line in prompt.splitlines():
            match = BATCH_LINE.match(line)
            if match:
                rows.append((match.group(1), match.group(4)))
        readback = []
        for label, desc in rows:
            row = {"label": label, "desc": desc, "verdict": verdict}
            if verdict == "audited":
                row["note"] = "read README.md:1 and traced the stated property"
                row["evidence"] = ["README.md:1"]
            else:
                row["reason"] = reason or "the target has no configuration files to check"
            readback.append(row)

        class Result:
            returncode = 0
            stderr = ""
            stdout = json.dumps({"readback": readback, "findings": []})
        return Result()
    return runner


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.orch = _orch(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def test_statement_is_required_unless_the_run_is_autonomous(self):
        with self.assertRaises(ValidationError):
            ensure_statement(self.orch)
        text = ensure_statement(self.orch, auto=True)
        self.assertGreaterEqual(len(text.split()), 12)
        self.assertEqual(P.read_statement(self.orch.root), text)

    def test_dry_run_prepares_the_lists_and_launches_nothing(self):
        result = campaign(self.orch, "web2.authz", "opencode", max_dispatches=2,
                          run=False, auto=True)
        self.assertEqual(result["stop"], "dry_run")
        self.assertEqual(len(result["dispatches"]), 1)
        self.assertFalse(result["dispatches"][0]["ran"])
        self.assertEqual(result["coverage"]["audited"], 0)
        for list_name in P.LISTS:
            self.assertTrue(any(item["list"] == list_name for item in P.load(self.orch.root)),
                            list_name)

    def test_one_run_ticks_the_batch_it_dispatched(self):
        result = campaign(self.orch, "web2.authz", "opencode", max_dispatches=1,
                          run=True, runner=_echo_runner(), auto=True)
        self.assertEqual(result["stop"], "max_dispatches")
        dispatch = result["dispatches"][0]
        self.assertTrue(dispatch["readback"])
        self.assertEqual(dispatch["audited"], len(dispatch["items"]))
        self.assertEqual(result["coverage"]["audited"], len(dispatch["items"]))
        self.assertTrue(C.verify(self.orch.root, target_root=self.orch.target_root)["ok"])

    def test_no_readback_ticks_nothing_and_stops(self):
        def runner(command, **kwargs):
            class Result:
                returncode = 0
                stderr = ""
                stdout = "I read the code and it looks fine."
            return Result()

        result = campaign(self.orch, "web2.authz", "opencode", max_dispatches=3,
                          run=True, runner=runner, auto=True)
        self.assertEqual(result["stop"], "no_readback")
        self.assertEqual(result["coverage"]["audited"], 0)

    def test_repeated_deferral_stops_the_loop(self):
        result = campaign(self.orch, "web2.authz", "opencode", max_dispatches=5,
                          run=True, runner=_echo_runner("deferred"), auto=True,
                          max_consecutive_deferrals=2)
        self.assertEqual(result["stop"], "repeated_deferral")
        self.assertEqual(len(result["dispatches"]), 2)
        self.assertEqual(result["coverage"]["audited"], 0)
        self.assertGreater(result["coverage"]["open"], 0)


if __name__ == "__main__":
    unittest.main()

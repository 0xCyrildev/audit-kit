"""Coverage is the coordinator's ledger, and the ledger must be checkable.

fourfold's split is only honest if the harness, not the auditor, records the tick. These tests
pin the readback contract: a label must be echoed, a description must match, an audited item
needs a citation that resolves, and a tick with no dispatch is refused by verification.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from streatham import coverage as C
from streatham import properties as P
from streatham.errors import ValidationError
from streatham.executor import dispatch_batch
from streatham.orchestrator import Orchestrator
from streatham.util import append_jsonl

from tests.helpers import ROLES, engagement

REPO = Path(__file__).resolve().parents[1]


def _tree(root: Path) -> None:
    (root / "api").mkdir(parents=True)
    (root / "api" / "orders.py").write_text(
        "def get_order(order_id):\n    return db.get(order_id)\n", encoding="utf-8"
    )
    (root / "README.md").write_text(
        "# shop\n\nThe server must never return an order that belongs to another user.\n",
        encoding="utf-8",
    )


def _orch(tmp: Path) -> Orchestrator:
    target = tmp / "target"
    target.mkdir()
    _tree(target)
    eng = engagement(agents=["web2.authz"], metadata={"target_root": str(target)})
    return Orchestrator(eng, home=REPO, state_root=tmp / "state")


def _seed(orch) -> list:
    P.write_statement(
        orch.root,
        "No caller may read another user's order, and every request must be authorized "
        "against the session identity the server issued.",
    )
    first = P.append(orch.root, {
        "list": "code_location",
        "text": "function get_order - read its validation and callers",
        "path": "api/orders.py", "symbol": "get_order", "risk": 5,
    }, target_root=orch.target_root)
    second = P.append(orch.root, {
        "list": "code_location", "text": "README.md - module-level code; read it whole",
        "path": "README.md", "risk": 3,
    }, target_root=orch.target_root)
    third = P.append(orch.root, {
        "list": "failure_mode",
        "text": "Object identifier trusted from the request without an ownership check",
        "attack_class": "authz_idor", "risk": 5,
    })
    return [first, second, third]


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.orch = _orch(Path(self._tmp.name))
        self.rows = _seed(self.orch)

    def tearDown(self):
        self._tmp.cleanup()

    def test_dispatch_labels_one_to_three_items(self):
        dispatch = C.create_dispatch(self.orch.root, "web2.authz", "opencode",
                                     self.rows[:3], "highest risk open items")
        self.assertEqual([row["label"] for row in dispatch["items"]], ["A", "B", "C"])
        self.assertEqual([row["item"] for row in dispatch["items"]],
                         [row["id"] for row in self.rows])
        with self.assertRaises(ValidationError):
            C.create_dispatch(self.orch.root, "web2.authz", "opencode",
                              self.rows + [self.rows[0]], "too many")
        with self.assertRaises(ValidationError):
            C.create_dispatch(self.orch.root, "web2.authz", "opencode",
                              [{"id": "P-9999"}], "unknown")

    def test_parse_readback_takes_the_last_valid_object(self):
        text = (
            'noise {"readback": [{"label": "A"}]} more noise\n'
            '```json\n{"readback": [{"label": "B"}], "findings": []}\n```'
        )
        parsed = C.parse_readback(text)
        self.assertEqual(parsed["readback"], [{"label": "B"}])
        self.assertIsNone(C.parse_readback("no json here"))

    def test_a_matching_readback_ticks_and_records_the_dispatch(self):
        dispatch = C.create_dispatch(self.orch.root, "web2.authz", "opencode",
                                     self.rows[:2], "why")
        readback = {"readback": [
            {"label": "A", "desc": self.rows[0]["text"], "verdict": "audited",
             "note": "read api/orders.py:1; the lookup is by id with no ownership predicate",
             "evidence": ["api/orders.py:1"]},
            {"label": "B", "desc": self.rows[1]["text"], "verdict": "deferred",
             "reason": "needs the deployment config to know whether the route is exposed"},
        ], "findings": [], "proposed_items": []}
        result = C.apply_readback(self.orch.root, dispatch["id"], readback,
                                  target_root=self.orch.target_root)
        self.assertEqual([row["item"] for row in result["audited"]], [self.rows[0]["id"]])
        self.assertEqual([row["item"] for row in result["deferred"]], [self.rows[1]["id"]])
        self.assertEqual(result["problems"], [])
        summary = C.summary(self.orch.root)
        self.assertEqual(summary["audited"], 1)
        self.assertEqual(summary["open"], 2)
        ledger = C.verify(self.orch.root, target_root=self.orch.target_root)
        self.assertTrue(ledger["ok"], ledger["problems"])

    def test_a_tick_needs_a_citation_that_resolves(self):
        dispatch = C.create_dispatch(self.orch.root, "web2.authz", "opencode",
                                     [self.rows[0]], "why")
        cases = [
            {"label": "A", "desc": self.rows[0]["text"], "verdict": "audited",
             "note": "read the handler and traced the path to the query"},
            {"label": "A", "desc": self.rows[0]["text"], "verdict": "audited",
             "note": "read the handler and traced the path to the query",
             "evidence": ["api/missing.py:1"]},
            {"label": "A", "desc": self.rows[0]["text"], "verdict": "audited",
             "note": "read the handler and traced the path to the query",
             "evidence": ["../outside.py:1"]},
        ]
        for row in cases:
            result = C.apply_readback(self.orch.root, dispatch["id"],
                                      {"readback": [row]},
                                      target_root=self.orch.target_root, by="coordinator")
            self.assertEqual(result["audited"], [])
            self.assertTrue(result["problems"])
        self.assertEqual(C.summary(self.orch.root)["audited"], 0)

    def test_a_mismatched_description_does_not_tick(self):
        dispatch = C.create_dispatch(self.orch.root, "web2.authz", "opencode",
                                     [self.rows[0]], "why")
        result = C.apply_readback(self.orch.root, dispatch["id"], {"readback": [
            {"label": "A", "desc": "something about DNS resolution",
             "verdict": "audited", "note": "x" * 40, "evidence": ["README.md:1"]},
        ]}, target_root=self.orch.target_root)
        self.assertEqual(result["audited"], [])
        self.assertIn("does not match", result["problems"][0]["problem"])

    def test_auditor_cannot_tick_its_own_batch(self):
        dispatch = C.create_dispatch(self.orch.root, "web2.authz", "opencode",
                                     [self.rows[0]], "why")
        with self.assertRaises(ValidationError):
            C.apply_readback(self.orch.root, dispatch["id"], {"readback": [
                {"label": "A", "desc": self.rows[0]["text"], "verdict": "audited",
                 "note": "x" * 40, "evidence": ["README.md:1"]},
            ]}, target_root=self.orch.target_root, by="web2.authz")

    def test_verification_refuses_a_tick_with_no_dispatch(self):
        append_jsonl(C.coverage_path(self.orch.root), {
            "item": self.rows[0]["id"], "list": "code_location", "verdict": "audited",
            "dispatch": None, "auditor": "web2.authz", "by": "coordinator",
            "note": "a tick nobody dispatched", "evidence": ["README.md:1"],
        })
        ledger = C.verify(self.orch.root, target_root=self.orch.target_root)
        self.assertFalse(ledger["ok"])
        self.assertTrue(any("no dispatch id" in problem for problem in ledger["problems"]))

    def test_batch_mixes_lists_but_shares_the_first_context(self):
        dispatch_rows = C.batch(self.orch.root, limit=3)
        self.assertGreaterEqual(len(dispatch_rows), 1)
        self.assertLessEqual(len(dispatch_rows), 3)
        first = dispatch_rows[0]
        for row in dispatch_rows[1:]:
            self.assertEqual(row["list"], first["list"])
            self.assertEqual(C._context_key(row), C._context_key(first))



class ExecutorBatchTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.orch = _orch(Path(self._tmp.name))
        self.rows = _seed(self.orch)

    def tearDown(self):
        self._tmp.cleanup()

    def test_dry_run_prompt_carries_the_property_and_the_labels(self):
        record = dispatch_batch(self.orch, "web2.authz", "opencode", self.rows[:2], "smoke")
        self.assertFalse(record["ran"])
        prompt = record["prompt"]
        self.assertIn("A: [code_location]", prompt)
        self.assertIn("B: [code_location]", prompt)
        self.assertIn("No caller may read another user's order", prompt)
        self.assertIn("readback", prompt)
        self.assertEqual(C.summary(self.orch.root)["audited"], 0)

    def test_a_fake_runner_ticks_only_the_matching_items(self):
        def runner(command, **kwargs):
            class Result:
                returncode = 0
                stderr = ""
                stdout = json.dumps({"readback": [
                    {"label": "A", "desc": self.rows[0]["text"], "verdict": "audited",
                     "note": "read api/orders.py:1; the lookup is by id with no predicate",
                     "evidence": ["api/orders.py:1"]},
                    {"label": "B", "desc": "an unrelated description", "verdict": "audited",
                     "note": "x" * 40, "evidence": ["README.md:1"]},
                ], "findings": []})
            return Result()

        record = dispatch_batch(self.orch, "web2.authz", "opencode", self.rows[:2],
                                "smoke", run=True, runner=runner)
        self.assertTrue(record["ran"])
        self.assertEqual([row["item"] for row in record["readback_result"]["audited"]],
                         [self.rows[0]["id"]])
        self.assertEqual(len(record["readback_result"]["problems"]), 1)
        self.assertEqual(C.summary(self.orch.root)["audited"], 1)


if __name__ == "__main__":
    unittest.main()

"""Blindspot measurement is deterministic and changes no verdict.

The report exists because a batch can be audited perfectly and still miss an unenumerated file or
an unclaimed asset. These tests pin the checks that do not depend on a model noticing its own
omissions, and that proposals are list additions rather than silent edits.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham import blindspot
from streatham import coverage as C
from streatham import properties as P
from streatham.orchestrator import Orchestrator
from streatham.surface import build_manifest
from streatham.util import append_jsonl, write_json

from tests.helpers import authz_claim, engagement

REPO = Path(__file__).resolve().parents[1]


def _orch(tmp: Path) -> Orchestrator:
    target = tmp / "target"
    (target / "api").mkdir(parents=True)
    (target / "api" / "orders.py").write_text("def get_order(x):\n    return x\n",
                                              encoding="utf-8")
    (target / "api" / "unlisted.py").write_text("def helper(x):\n    return x\n",
                                                encoding="utf-8")
    (target / "README.md").write_text(
        "# shop\n\nThe server must never return an order that belongs to another user.\n",
        encoding="utf-8",
    )
    eng = engagement(agents=["web2.authz"], metadata={"target_root": str(target)})
    orch = Orchestrator(eng, home=REPO, state_root=tmp / "state")
    write_json(orch.root / "target_manifest.json", build_manifest(target))
    P.write_statement(
        orch.root,
        "No caller may read another user's order, and every request must be authorized "
        "against the session identity the server issued.",
    )
    P.append(orch.root, {"list": "property",
                         "text": "Tenant isolation: no request reads another tenant."})
    P.append(orch.root, {"list": "code_location",
                         "text": "function get_order - read its validation and callers",
                         "path": "api/orders.py", "symbol": "get_order", "risk": 5},
             target_root=orch.target_root)
    return orch


class BlindspotTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.orch = _orch(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def test_unenumerated_source_and_unaudited_property_are_both_reported(self):
        data = blindspot.assess(self.orch)
        spots = {row["spot"] for row in data["findings"]}
        self.assertIn("source files outside the code lens", spots)
        self.assertIn("property tree never audited", spots)
        missing = next(row for row in data["findings"]
                       if row["spot"] == "source files outside the code lens")
        self.assertIn("api/unlisted.py", missing["starting_points"])
        self.assertNotIn("api/orders.py", missing["starting_points"])

    def test_a_finding_without_a_property_is_a_blindspot(self):
        self.orch.store.submit(
            authz_claim(produced_by="web2.authz",
                        evidence=[{"kind": "code", "ref": "api/orders.py:1",
                                   "note": "lookup by supplied id"}]),
            role=self.orch.roles.get("web2.authz"),
        )
        data = blindspot.assess(self.orch)
        self.assertIn("findings without a property anchor",
                      {row["spot"] for row in data["findings"]})

    def test_a_tick_with_no_citation_is_reported(self):
        item = P.load(self.orch.root)[1]
        append_jsonl(C.coverage_path(self.orch.root), {
            "item": item["id"], "list": item["list"], "verdict": "audited",
            "dispatch": None, "auditor": "web2.authz", "by": "coordinator",
            "note": "claimed without a citation", "evidence": [],
        })
        data = blindspot.assess(self.orch)
        self.assertIn("audited items with no citation",
                      {row["spot"] for row in data["findings"]})

    def test_proposals_are_append_only_and_close_the_gap_they_name(self):
        before = len(P.load(self.orch.root))
        proposals = blindspot.propose(self.orch)
        paths = {row.get("path") for row in proposals if row["list"] == "code_location"}
        self.assertIn("api/unlisted.py", paths)
        result = P.append_many(self.orch.root, proposals, target_root=self.orch.target_root)
        self.assertGreater(len(result["stored"]), 0)
        self.assertEqual(len(P.load(self.orch.root)), before + len(result["stored"]))
        after = blindspot.assess(self.orch)
        missing = [row for row in after["findings"]
                   if row["spot"] == "source files outside the code lens"]
        self.assertEqual(missing, [])

    def test_report_is_a_deliverable(self):
        result = blindspot.report(self.orch)
        path = Path(result["report"])
        text = path.read_text(encoding="utf-8")
        self.assertIn("# Blindspot report", text)
        self.assertIn("## Candidate blind spots", text)
        self.assertIn("not findings", text)


if __name__ == "__main__":
    unittest.main()

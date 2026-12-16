"""The integrity assessment checks cross-references, tracks and report freshness.

It is read-only: it reports problems and never changes the engagement.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from streatham.integrity import assess
from streatham.orchestrator import Orchestrator
from streatham.scope import compute_scope_digest
from streatham.util import read_json, write_json

from tests.helpers import REPO, authz_claim, engagement, registry

SCENARIO = REPO / "config" / "scenarios" / "dryrun_web2.json"


class TrackTests(unittest.TestCase):
    def test_executed_track_needs_a_poc_purpose(self):
        with tempfile.TemporaryDirectory() as tmp:
            orch = Orchestrator(engagement(dry_run=True), home=REPO, dry_run=True,
                                state_root=Path(tmp) / "a")
            self.assertEqual(orch.confirmation_tracks(), ["executed", "static"])

            eng = engagement()
            eng["scope"]["assets"][0]["allowed_purposes"] = []
            eng["authorization"]["scope_sha256"] = compute_scope_digest(eng["scope"])
            source_only = Orchestrator(eng, home=REPO, dry_run=False,
                                       state_root=Path(tmp) / "b")
            self.assertEqual(source_only.confirmation_tracks(), ["static"])


class ManualPassBudgetTests(unittest.TestCase):
    def test_spent_engagement_blocks_a_manual_brief(self):
        from streatham.errors import BudgetExhausted
        with tempfile.TemporaryDirectory() as tmp:
            orch = Orchestrator(engagement(dry_run=True), home=REPO, dry_run=True,
                                state_root=Path(tmp) / "s")
            orch.preflight()
            orch.budget.charge("web2.authz", "wall_seconds", 120, source="orchestrator")
            with self.assertRaises(BudgetExhausted):
                orch.brief("web2.authz", 1)


class IntegrityTests(unittest.TestCase):
    def test_healthy_dry_run_assesses_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "state"
            from streatham.dryrun import run_scenario
            run_scenario(SCENARIO, REPO, out)
            scenario = json.loads(SCENARIO.read_text(encoding="utf-8"))
            orch = Orchestrator(scenario["engagement"], home=REPO, dry_run=True, state_root=out)
            result = assess(orch)
            self.assertTrue(result["ok"], result["problems"])
            self.assertEqual(result["problems"], [])
            self.assertIn("store", result["checks"])

    def test_stale_report_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "state"
            from streatham.dryrun import run_scenario
            run_scenario(SCENARIO, REPO, out)
            scenario = json.loads(SCENARIO.read_text(encoding="utf-8"))
            orch = Orchestrator(scenario["engagement"], home=REPO, dry_run=True, state_root=out)
            meta = read_json(out / "report_meta.json")
            meta["theoretical"] = []
            write_json(out / "report_meta.json", meta)
            result = assess(orch)
            self.assertFalse(result["ok"])
            self.assertTrue(any("report is stale" in problem for problem in result["problems"]))

    def test_vanished_evidence_ref_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            target = tmp / "target"
            (target / "api").mkdir(parents=True)
            cited = target / "api" / "orders.py"
            cited.write_text("\n".join(f"line {i}" for i in range(1, 51)) + "\n", encoding="utf-8")
            eng = engagement(dry_run=True, metadata={"target_root": str(target)})
            orch = Orchestrator(eng, home=REPO, dry_run=True, state_root=tmp / "state")
            stored = orch.store.submit(authz_claim(), role=registry().get("web2.authz"))
            self.assertEqual(stored["status"], "unverified")
            cited.unlink()
            result = assess(orch)
            self.assertFalse(result["ok"])
            self.assertTrue(any("evidence ref" in problem for problem in result["problems"]))

    def test_assessment_never_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "state"
            from streatham.dryrun import run_scenario
            run_scenario(SCENARIO, REPO, out)
            scenario = json.loads(SCENARIO.read_text(encoding="utf-8"))
            orch = Orchestrator(scenario["engagement"], home=REPO, dry_run=True, state_root=out)
            before = sorted((p.name, p.stat().st_size) for p in out.iterdir() if p.is_file())
            assess(orch)
            after = sorted((p.name, p.stat().st_size) for p in out.iterdir() if p.is_file())
            self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()

"""End-to-end dry run: the real pipeline over a synthetic target, executing nothing."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from streatham.dryrun import run_scenario
from streatham.errors import ValidationError
from streatham.store import ClaimStore
from streatham.scope import load_guard

from tests.helpers import REPO

SCENARIO = REPO / "config" / "scenarios" / "dryrun_web2.json"


class DryRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls._tmp.name) / "state"
        cls.result = run_scenario(SCENARIO, REPO, cls.out)
        cls.scenario = json.loads(SCENARIO.read_text(encoding="utf-8"))
        cls.guard = load_guard(cls.scenario["engagement"], dry_run=True)
        cls.store = ClaimStore(cls.out, cls.scenario["engagement"]["id"], scope=cls.guard,
                               roles=None)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_run_completes(self):
        self.assertEqual(self.result["status"]["status"], "complete")

    def test_store_verifies(self):
        report = self.store.verify()
        self.assertGreater(report["claims"], 0)
        self.assertGreater(report["challenges"], 0)

    def test_report_is_written_and_lists_rejections(self):
        report = Path(self.out) / "report.md"
        self.assertTrue(report.exists())
        text = report.read_text(encoding="utf-8")
        self.assertIn("Confirmed findings", text)
        self.assertIn("Rejected hypotheses (mandatory)", text)
        self.assertIn("SIMULATED", text)

    def test_patterns_are_systemic_observations_not_findings(self):
        report = json.loads((Path(self.out) / "emergent_patterns.json").read_text(encoding="utf-8"))
        self.assertTrue(report["enabled"])
        self.assertTrue(report["patterns"])
        for pattern in report["patterns"]:
            with self.subTest(pattern=pattern["kind"]):
                self.assertTrue(pattern["never_a_finding"])
                self.assertIsNone(pattern["severity"])
                for claim_id in pattern["support_claims"]:
                    self.assertIsNotNone(self.store.get(claim_id))

    def test_guardrail_hypotheses_start_unverified(self):
        report = json.loads(
            (Path(self.out) / "guardrail_bypass_hypotheses.json").read_text(encoding="utf-8")
        )
        self.assertTrue(report["enabled"])
        self.assertTrue(report["generated"])
        for row in report["generated"]:
            with self.subTest(claim=row["claim_id"]):
                self.assertEqual(row["status"], "unverified")
                self.assertEqual(self.store.get(row["claim_id"])["origin"], "guardrail_bypass")

    def test_every_confirmation_has_two_exploits_and_a_control(self):
        findings = [c for c in self.store.all() if c["status"] == "poc-confirmed"]
        self.assertGreater(len(findings), 0)
        for claim in findings:
            triage = self.store.triage_records(claim["id"])[-1]
            runs = triage["runs"]
            self.assertEqual(len([r for r in runs if not r["negative"]]), 2, claim["id"])
            self.assertEqual(len([r for r in runs if r["negative"]]), 1, claim["id"])
            self.assertTrue(all(r["simulated"] for r in runs), claim["id"])

    def test_second_run_into_the_same_state_is_refused(self):
        with self.assertRaises(ValidationError):
            run_scenario(SCENARIO, REPO, self.out)


if __name__ == "__main__":
    unittest.main()

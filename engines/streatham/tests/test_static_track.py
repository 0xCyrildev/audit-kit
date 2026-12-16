"""The static confirmation track: source proof without executing anything.

It is a separate track on purpose. A static confirmation may never report runs, must
list every cited line it re-read, and must record a falsification attempt; the report
keeps it apart from poc-confirmed findings.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham.errors import StoreError, TriagerError, ValidationError
from streatham.orchestrator import Orchestrator
from streatham.report import write_report

from tests.helpers import REPO, authz_claim, engagement, prepare_rebutted, registry


def _record(claim, **overrides):
    base = {
        "claim_id": claim["id"], "actor": "triager", "verdict": "static-confirmed",
        "execution": "none", "severity": "medium",
        "justification": (
            "The handler loads the order by the supplied id and never applies a tenant "
            "predicate, so any authenticated caller reaches another tenant's invoice."
        ),
        "root_cause": "The authorization check covers the caller, not the object.",
        "root_cause_fix": (
            "Scope the query by the session tenant and verify ownership before serialization."
        ),
        "static_argument": (
            "api/orders.py:42 passes the path id straight to findById and returns the row; "
            "no middleware in this route scopes the query."
        ),
        "reviewed_refs": ["api/orders.py:42"],
        "falsification": (
            "Searched this route and the repository for a tenant predicate or an ownership "
            "check; neither exists on the path."
        ),
        "trigger_preconditions": ["An authenticated caller knows an order id"],
        "exploit_path": ["Authenticate as tenant A", "Request tenant B's order id",
                         "Receive tenant B's invoice"],
        "impact": {"summary": "Cross-tenant read of invoice data", "quantified": False},
    }
    base.update(overrides)
    return base


class StaticTrackTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.target = self.tmp / "target"
        (self.target / "api").mkdir(parents=True)
        (self.target / "api" / "orders.py").write_text(
            "\n".join(f"line {i}" for i in range(1, 51)) + "\n", encoding="utf-8")
        eng = engagement(dry_run=True, metadata={"target_root": str(self.target)})
        self.orch = Orchestrator(eng, home=REPO, dry_run=True, state_root=self.tmp / "state")
        self.store = self.orch.store
        self.reg = registry()

    def tearDown(self):
        self._tmp.cleanup()

    def _rebutted(self, context=None):
        return prepare_rebutted(self.store, self.reg, context=context)

    def _static(self, claim, **overrides):
        record = _record(claim, **overrides)
        claim_id = record.pop("claim_id")
        for key in ("actor", "verdict", "execution"):
            record.pop(key)
        return self.orch.triager.static_triage(claim_id, **record)

    def test_static_confirmation_is_recorded_and_kept_apart(self):
        claim = self._rebutted()
        result = self._static(claim)
        stored = result["claim"]
        self.assertEqual(stored["status"], "statically-confirmed")
        self.assertEqual(stored["severity"], "medium")
        self.assertTrue(self.store.verify())
        stats = self.store.stats()
        self.assertEqual(stats["findings"], 0)
        self.assertEqual(stats["static_findings"], 1)

    def test_runs_may_not_be_reported_on_the_static_track(self):
        claim = self._rebutted()
        with self.assertRaises(ValidationError):
            self.store.triage(_record(claim, runs=[{"variant_id": "v1", "success": True}]))

    def test_execution_must_be_explicitly_none(self):
        claim = self._rebutted()
        with self.assertRaises(ValidationError):
            self.store.triage(_record(claim, execution="sandbox"))

    def test_falsification_is_mandatory(self):
        claim = self._rebutted()
        with self.assertRaises(ValidationError):
            self._static(claim, falsification="")

    def test_every_cited_line_must_be_re_read(self):
        claim = self._rebutted()
        with self.assertRaises(ValidationError) as caught:
            self._static(claim, reviewed_refs=["api/orders.py:1"])
        self.assertIn("did not re-read", str(caught.exception))
        with self.assertRaises(ValidationError):
            self._static(claim, reviewed_refs=[])

    def test_unresolvable_reviewed_ref_is_refused(self):
        claim = self._rebutted()
        with self.assertRaises(ValidationError):
            self._static(claim, reviewed_refs=["api/orders.py:42", "api/nope.ts:9"])

    def test_reviewer_context_must_differ_from_the_producers(self):
        claim = self._rebutted(context="ctx-a")
        with self.assertRaises(ValidationError) as caught:
            self._static(claim, reviewer_context="ctx-a")
        self.assertIn("independent context", str(caught.exception))
        result = self._static(claim, reviewer_context="ctx-b")
        self.assertEqual(result["claim"]["status"], "statically-confirmed")

    def test_high_severity_needs_a_named_boundary(self):
        claim = self._rebutted()
        with self.assertRaises(ValidationError) as caught:
            self._static(claim, severity="high")
        self.assertIn("trust boundary", str(caught.exception))
        result = self._static(claim, severity="high", boundary="tenant isolation")
        self.assertEqual(result["claim"]["severity"], "high")

    def test_requires_a_survived_challenge(self):
        stored = self.store.submit(authz_claim(), role=self.reg.get("web2.authz"))
        with self.assertRaises(TriagerError):
            self._static(stored)

    def test_report_separates_static_from_executed(self):
        claim = self._rebutted()
        self._static(claim)
        self.orch.preflight()
        write_report(self.orch)
        text = (self.store.root / "report.md").read_text(encoding="utf-8")
        self.assertIn("## Statically confirmed (source proof - not executed)", text)
        self.assertIn("NOT EXECUTED", text)
        self.assertIn("static findings (not executed) 1", text)
        confirmed = text.split("## Confirmed findings", 1)[1].split("## Statically confirmed", 1)[0]
        self.assertNotIn(claim["id"], confirmed)


if __name__ == "__main__":
    unittest.main()

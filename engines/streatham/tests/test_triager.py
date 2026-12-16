"""The triager: reruns, two distinct exploits, one clean negative control, defaults to no."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham.sandbox import SandboxManager
from streatham.triager import Triager
from streatham.verbosity import preset

from tests.helpers import (
    authz_claim,
    engagement,
    make_store,
    poc_manifest,
    prepare_rebutted,
    triage_record,
)


class TriagerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.store, self.guard, self.reg = make_store(base / "state", engagement(dry_run=True))
        self.sandbox = SandboxManager(
            base / "sandbox", self.guard, {"backend": "null"}, dry_run=True
        )
        self.triager = Triager(self.store, self.sandbox, preset("intense"))
        self.claim = prepare_rebutted(self.store, self.reg)
        self.cid = self.claim["id"]

    def outcomes(self, mode: str = "success") -> None:
        good = {"exit": 0, "stdout": "VULN-CONFIRMED\n", "simulated_seconds": 0.01}
        bad = {"exit": 0, "stdout": "not vulnerable\n", "simulated_seconds": 0.01}
        control = {"exit": 0, "stdout": "control clean\n", "simulated_seconds": 0.01}
        self.sandbox.outcomes[self.cid] = {
            "v1": dict(good) if mode in {"success", "one"} else dict(bad),
            "v2": dict(good) if mode == "success" else dict(bad),
            "control": dict(control) if mode != "dirty-control" else dict(good),
        }

    def triage(self, manifest=None, **overrides):
        record = triage_record(self.cid)
        args = {
            "severity": record["severity"],
            "justification": record["justification"],
            "trigger_preconditions": record["trigger_preconditions"],
            "exploit_path": record["exploit_path"],
            "root_cause": record["root_cause"],
            "root_cause_fix": record["root_cause_fix"],
            "impact": record["impact"],
            "similarity_review": record["similarity_review"],
            "tested_by": "unit-test triager rerun",
        }
        args.update(overrides)
        return self.triager.triage(self.cid, manifest=manifest or poc_manifest(self.cid), **args)

    def test_two_successes_and_a_clean_control_confirm(self):
        self.outcomes("success")
        result = self.triage()
        self.assertEqual(result["verdict"], "confirmed")
        claim = self.store.get(self.cid)
        self.assertEqual(claim["status"], "poc-confirmed")
        receipt = self.store.triage_records(self.cid)[-1]
        self.assertEqual(receipt["verdict"], "confirmed")
        self.assertTrue(all(r["clean_snapshot"] for r in receipt["runs"]))
        self.assertEqual(len([r for r in receipt["runs"] if not r["negative"]]), 2)
        self.assertEqual(len([r for r in receipt["runs"] if r["negative"]]), 1)

    def test_one_success_is_insufficient_not_a_finding(self):
        self.outcomes("one")
        result = self.triage()
        self.assertEqual(result["verdict"], "insufficient")
        self.assertEqual(self.store.get(self.cid)["status"], "rebutted")
        self.assertEqual(self.store.stats()["findings"], 0)
        self.assertIn("three-run rule", result["triage"]["reason"])

    def test_dirty_negative_control_is_a_harness_false_positive(self):
        self.outcomes("dirty-control")
        result = self.triage()
        self.assertEqual(result["verdict"], "unclear")
        self.assertEqual(self.store.get(self.cid)["status"], "rebutted")
        self.assertIn("harness false positive", result["triage"]["reason"])

    def test_manifest_input_files_are_not_scanned_for_the_observable(self):
        # The PoC source necessarily contains the marker it prints; scanning the
        # attacker's own input files would dirty every negative control.
        self.outcomes("success")
        manifest = poc_manifest(self.cid)
        manifest["files"]["poc.py"] = "# VULN-CONFIRMED is the marker this PoC prints\n"
        result = self.triage(manifest=manifest)
        self.assertEqual(result["verdict"], "confirmed")

    def test_all_exploits_failing_rejects_a_vulnerability(self):
        self.outcomes("fail")
        result = self.triage()
        self.assertEqual(result["verdict"], "rejected")
        claim = self.store.get(self.cid)
        self.assertEqual(claim["status"], "rejected")
        self.assertEqual(claim["rejection_code"], "poc_failed")

    def test_swapped_manifest_is_refused_before_execution(self):
        claim = self.store.submit(
            authz_claim(target_component="api:/invoices/{id}"),
            role=self.reg.get("web2.authz"),
        )
        cid = claim["id"]
        self.store.attach_poc(cid, "web2.authz", poc_manifest(cid))
        challenge = self.store.add_challenge(
            cid, challenger="web2.api", attack_type="mitigation_exists",
            argument="A tenant-scoped middleware may run before the handler and rewrite the "
                     "identifier, which would make the substitution impossible.",
            basis="reviewed api/orders.py and the middleware registration order",
        )
        self.store.respond(
            challenge["id"], responder="web2.authz", outcome="rebut",
            argument="The middleware writes the tenant into the session and the handler ignores "
                     "it when selecting the row.",
        )
        swapped = poc_manifest(cid)
        swapped["files"]["poc.py"] = "# a different payload than the frozen manifest\n"
        record = triage_record(cid)
        result = self.triager.triage(
            cid, manifest=swapped,
            severity=record["severity"], justification=record["justification"],
            trigger_preconditions=record["trigger_preconditions"],
            exploit_path=record["exploit_path"], root_cause=record["root_cause"],
            root_cause_fix=record["root_cause_fix"], impact=record["impact"],
            similarity_review=record["similarity_review"],
        )
        self.assertEqual(result["verdict"], "unclear")
        self.assertIn("frozen at submission", result["triage"]["reason"])
        self.assertEqual(self.store.stats()["findings"], 0)

    def test_manifest_with_one_exploit_is_insufficient(self):
        self.outcomes("success")
        manifest = poc_manifest(self.cid)
        manifest["variants"] = [v for v in manifest["variants"] if v["id"] != "v2"]
        result = self.triager.triage(self.cid, manifest=manifest)
        self.assertEqual(result["verdict"], "insufficient")
        self.assertIn("three-run rule", result["triage"]["reason"])

    def test_similar_rejection_requires_a_documented_review(self):
        first = prepare_rebutted(
            self.store, self.reg,
            hypothesis=(
                "The invoice detail endpoint returns another tenant's invoice when the caller "
                "substitutes a sequential invoice identifier, because the query has no tenant "
                "predicate."
            ),
        )
        self.sandbox.outcomes[first["id"]] = {
            "v1": {"exit": 0, "stdout": "not vulnerable\n", "simulated_seconds": 0.01},
            "v2": {"exit": 0, "stdout": "not vulnerable\n", "simulated_seconds": 0.01},
            "control": {"exit": 0, "stdout": "control clean\n", "simulated_seconds": 0.01},
        }
        record = triage_record(first["id"])
        self.triager.triage(
            first["id"], manifest=poc_manifest(first["id"]),
            severity=record["severity"], justification=record["justification"],
            trigger_preconditions=record["trigger_preconditions"],
            exploit_path=record["exploit_path"], root_cause=record["root_cause"],
            root_cause_fix=record["root_cause_fix"], impact=record["impact"],
            similarity_review=record["similarity_review"],
        )
        self.outcomes("success")
        result = self.triage(similarity_review=None)
        self.assertEqual(result["verdict"], "insufficient")
        self.assertIn("similar prior rejection", result["triage"]["reason"])

    def test_theoretical_catalogue_needs_the_feature_and_a_survived_challenge(self):
        result = self.triager.catalogue_theoretical(
            self.cid, confidence=0.3,
            reason=(
                "The operator console requires a real browser session and this engagement has no "
                "browser sandbox, so no local executable PoC can be built here."
            ),
        )
        self.assertEqual(result["verdict"], "theoretical")
        claim = self.store.get(self.cid)
        self.assertEqual(claim["status"], "unconfirmed-theoretical")
        self.assertEqual(claim["confidence"], 0.3)

    def test_theoretical_is_disabled_at_standard_verbosity(self):
        triager = Triager(self.store, self.sandbox, preset("standard"))
        with self.assertRaises(Exception):
            triager.catalogue_theoretical(
                self.cid, confidence=0.3,
                reason=(
                    "The operator console requires a real browser session and this engagement has "
                    "no browser sandbox, so no local executable PoC can be built here."
                ),
            )


if __name__ == "__main__":
    unittest.main()

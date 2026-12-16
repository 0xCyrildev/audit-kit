"""Severity arithmetic, correlation and control-bypass generation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham.correlation import CorrelationEngine
from streatham.errors import ValidationError
from streatham.guardrails import GuardrailEngine
from streatham.severity import (
    chain_ceiling,
    critical_chain_allowed,
    validate_chain_severity,
    validate_impact,
    validate_severity,
)
from streatham.verbosity import preset

from tests.helpers import authz_claim, make_store


class SeverityTests(unittest.TestCase):
    def test_chain_ceilings(self):
        self.assertEqual(chain_ceiling(["low", "low"]), "medium")
        self.assertEqual(chain_ceiling(["low", "low"], "trust_boundary"), "high")
        self.assertEqual(chain_ceiling(["low", "medium"]), "high")
        self.assertEqual(chain_ceiling(["medium", "medium"]), "high")
        self.assertEqual(chain_ceiling(["medium", "medium"], "fund_custody"), "critical")
        self.assertEqual(chain_ceiling(["high", "low"]), "high")
        self.assertEqual(chain_ceiling(["critical", "low"]), "critical")

    def test_a_chain_may_not_exceed_its_ceiling(self):
        validate_chain_severity("high", ["medium", "medium"], "trust_boundary")
        with self.assertRaises(ValidationError):
            validate_chain_severity("critical", ["medium", "medium"], "trust_boundary")

    def test_critical_needs_one_independently_confirmed_link(self):
        self.assertFalse(critical_chain_allowed(["critical", "unverified"], ["unverified", "unverified"]))
        self.assertTrue(critical_chain_allowed(["critical", "unverified"], ["poc-confirmed", "unverified"]))

    def test_high_impact_must_say_what_is_lost(self):
        with self.assertRaises(ValidationError):
            validate_impact(None, "high")
        with self.assertRaises(ValidationError):
            validate_impact({"summary": "bad"}, "high")
        validate_impact({"summary": "A tenant can read another tenant's invoices.",
                         "quantified": False}, "high")

    def test_quantified_impact_needs_a_bound_price_and_method(self):
        with self.assertRaises(ValidationError):
            validate_impact({
                "summary": "Drains the pool of its entire TVL.",
                "quantified": True,
                "bound_type": "tvl",
            }, "critical")
        validate_impact({
            "summary": "Drains the pool of its entire TVL.",
            "quantified": True,
            "bound_type": "tvl",
            "price_source": "protocol accounting snapshot at block 100",
            "method": "sum of token balances times the pool's own oracle price",
        }, "critical")

    def test_unknown_severity_is_refused(self):
        with self.assertRaises(ValidationError):
            validate_severity("severe")


class ControlObservationMixin:
    def submit_control(self):
        claim = authz_claim(
            target_component="console:/admin/users",
            claim_type="control_observation",
            attack_class="",
            control={
                "kind": "client_validation",
                "description": "The admin console hides role controls in JavaScript but the API "
                               "accepts role fields from any authenticated caller.",
                "enforcement": "client",
            },
            hypothesis=(
                "The admin console's role editor is the only place role changes are validated, "
                "because the API accepts a role field from any authenticated caller and trusts "
                "the client to hide it."
            ),
            self_doubt=(
                "If the API schema allowlists writable profile fields and rejects a role change "
                "from a non-administrator, the client-side validation is not the only control and "
                "this observation is wrong."
            ),
        )
        return self.store.submit(claim, role=self.reg.get("web2.authz"))


class EngineTests(unittest.TestCase, ControlObservationMixin):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store, self.guard, self.reg = make_store(Path(self._tmp.name) / "state")

    def test_correlation_is_disabled_at_standard_verbosity(self):
        engine = CorrelationEngine(self.store, self.reg, preset("standard"))
        result = engine.correlate()
        self.assertFalse(result["enabled"])
        self.assertEqual(result["created"], [])

    def test_correlation_with_no_claims_creates_nothing(self):
        engine = CorrelationEngine(self.store, self.reg, preset("intense"))
        result = engine.correlate()
        self.assertTrue(result["enabled"])
        self.assertEqual(result["created"], [])

    def test_guardrails_are_disabled_at_standard_verbosity(self):
        control = self.submit_control()
        self.assertEqual(control["status"], "unverified")
        engine = GuardrailEngine(self.store, self.reg, preset("standard"))
        report = engine.generate()
        self.assertFalse(report["enabled"])
        self.assertEqual(report["generated"], [])

    def test_guardrails_generate_unverified_claims_for_a_known_control(self):
        self.submit_control()
        engine = GuardrailEngine(self.store, self.reg, preset("intense"))
        report = engine.generate()
        self.assertTrue(report["enabled"])
        self.assertEqual(len(report["generated"]), 3)
        for row in report["generated"]:
            claim = self.store.get(row["claim_id"])
            self.assertEqual(claim["status"], "unverified")
            self.assertEqual(claim["origin"], "guardrail_bypass")
            self.assertEqual(claim["produced_by"], "system.guardrails")
            self.assertFalse(claim.get("severity"))
        second = engine.generate()
        self.assertEqual(second["generated"], [])
        self.assertTrue(second["uncovered"])


if __name__ == "__main__":
    unittest.main()

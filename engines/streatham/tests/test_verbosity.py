"""Verbosity changes depth, never scope. An override is allowed; it is auditable."""

from __future__ import annotations

import unittest

from streatham.errors import ConfigError, ScopeError
from streatham.scope import load_guard
from streatham.verbosity import LEVELS, from_config, recommend

from tests.helpers import engagement


class RecommendationTests(unittest.TestCase):
    def test_high_risk_profile_recommends_maximum(self):
        rec = recommend({
            "tvl_usd": 200_000_000,
            "previously_breached": True,
            "production_funds": True,
        })
        self.assertEqual(rec["level"], "maximum")
        self.assertGreaterEqual(rec["score"], 5)
        self.assertTrue(rec["reasons"])

    def test_moderate_risk_recommends_intense(self):
        rec = recommend({"auth_critical": True, "payment_critical": True})
        self.assertEqual(rec["level"], "intense")

    def test_empty_profile_recommends_standard(self):
        self.assertEqual(recommend({})["level"], "standard")

    def test_auto_uses_the_recommendation(self):
        eng = engagement(level="auto")
        eng["risk_profile"] = {"auth_critical": True, "payment_critical": True}
        value = from_config(eng)
        self.assertEqual(value.level, "intense")
        self.assertEqual(value.source, "auto")

    def test_override_needs_a_reason(self):
        eng = engagement(level="maximum")
        eng["verbosity"] = {"level": "maximum", "override": {"level": "standard"}}
        with self.assertRaises(ConfigError):
            from_config(eng)

    def test_override_is_recorded_as_an_override(self):
        eng = engagement(level="standard")
        eng["verbosity"] = {
            "level": "standard",
            "override": {"level": "maximum", "reason": "high-value target needs deeper review"},
        }
        value = from_config(eng)
        self.assertEqual(value.level, "maximum")
        self.assertEqual(value.source, "override")

    def test_verbosity_may_not_carry_scope(self):
        eng = engagement(level="standard")
        eng["verbosity"] = {"level": "standard", "scope": {"assets": []}}
        with self.assertRaises(ConfigError):
            from_config(eng)

    def test_bypass_count_cannot_fall_below_the_preset(self):
        eng = engagement(level="intense")
        eng["verbosity"] = {"level": "intense", "bypasses_per_control": 1}
        with self.assertRaises(ConfigError):
            from_config(eng)


class ScopeInvarianceTests(unittest.TestCase):
    """The exact test promised in verbosity.py and report.py."""

    def _decisions(self, level: str) -> tuple:
        eng = engagement(level=level)
        guard = load_guard(eng)
        out = []
        for asset_id in ("app", "ghost"):
            for purpose in ("poc", "recon", "build"):
                try:
                    out.append(("asset", asset_id, purpose,
                                guard.require_asset(asset_id, purpose).id))
                except ScopeError as exc:
                    out.append(("asset", asset_id, purpose, type(exc).__name__))
        try:
            out.append(("sandbox", guard.require_sandbox("app", "poc").id))
        except ScopeError as exc:
            out.append(("sandbox", type(exc).__name__))
        try:
            out.append(("recon", guard.require_recon(
                "app", "GET", "https://api.example.com/status").id))
        except ScopeError as exc:
            out.append(("recon", type(exc).__name__))
        return tuple(out)

    def test_every_level_makes_identical_scope_decisions(self):
        baseline = self._decisions("standard")
        for level in LEVELS:
            with self.subTest(level=level):
                self.assertEqual(self._decisions(level), baseline)

    def test_levels_change_depth(self):
        standard = from_config(engagement(level="standard"))
        maximum = from_config(engagement(level="maximum"))
        self.assertGreater(maximum.passes_per_phase, standard.passes_per_phase)
        self.assertGreater(maximum.bypasses_per_control, standard.bypasses_per_control)
        self.assertTrue(maximum.combinatorial_sweep)
        self.assertFalse(standard.combinatorial_sweep)


if __name__ == "__main__":
    unittest.main()

"""Confirmation plans are advice: they never run, never grant, never confirm."""

from __future__ import annotations

import unittest

from streatham import confirmers


def _claim(**overrides):
    base = {
        "id": "C-0001", "attack_class": "injection_sql",
        "target_component": "api:/report", "hypothesis": "The sort parameter reaches ORDER BY.",
        "technique": "union in ORDER BY", "meta": {},
    }
    base.update(overrides)
    return base


class ClassifyTests(unittest.TestCase):
    def test_attack_class_mapping(self):
        self.assertEqual(confirmers.classify(_claim()), "sqli")
        self.assertEqual(confirmers.classify(_claim(attack_class="injection_command")),
                         "command-injection")
        self.assertEqual(confirmers.classify(_claim(attack_class="injection_template")),
                         "templated")

    def test_explicit_cwe_wins_over_class(self):
        claim = _claim(attack_class="injection_sql", meta={"cwe": "CWE-78"})
        self.assertEqual(confirmers.classify(claim), "command-injection")

    def test_text_keywords(self):
        claim = _claim(attack_class="authz_idor",
                       hypothesis="The handler concatenates the argument into a shell command, a command injection.")
        self.assertEqual(confirmers.classify(claim), "command-injection")

    def test_template_fallback_for_cve(self):
        claim = _claim(attack_class="business_logic", meta={"cve": "CVE-0000-0001"})
        self.assertEqual(confirmers.classify(claim), "templated")

    def test_unmapped_claim_has_no_confirmer(self):
        claim = _claim(attack_class="authz_idor", hypothesis="A tenant is not bound.",
                       meta={})
        self.assertIsNone(confirmers.classify(claim))


class PlanTests(unittest.TestCase):
    def test_plan_never_runs_and_names_the_gate(self):
        result = confirmers.plan(_claim(), target="http://127.0.0.1:8080/report?sort=1")
        self.assertFalse(result["ran"])
        self.assertEqual(result["tool"], "sqlmap")
        self.assertEqual(result["cwe"], "CWE-89")
        self.assertIn("sqlmap --batch -u http://127.0.0.1:8080/report?sort=1",
                      result["command"])
        self.assertFalse(result["tool_allowed_as_poc_binary"])
        self.assertIn("plan only", result["reason"])
        self.assertIn("not one of the allowed PoC binaries", result["reason"])

    def test_plan_without_target_stays_a_placeholder(self):
        result = confirmers.plan(_claim())
        self.assertIn("<target>", result["command"])
        self.assertFalse(result["ran"])

    def test_plan_for_unmapped_claim(self):
        result = confirmers.plan(_claim(attack_class="authz_idor", hypothesis="x", meta={}))
        self.assertIsNone(result["tool"])
        self.assertFalse(result["ran"])

    def test_allowlisted_binary_changes_only_the_advice(self):
        result = confirmers.plan(_claim(), target="http://t/", allowed_binaries=["sqlmap"])
        self.assertTrue(result["tool_allowed_as_poc_binary"])
        self.assertNotIn("not one of the allowed", result["reason"])


class StatusTests(unittest.TestCase):
    markers = ["is vulnerable"]

    def test_needs_exit_zero_and_a_marker(self):
        self.assertEqual(confirmers.decide_status(0, "target is vulnerable", self.markers),
                         "confirmed")
        self.assertEqual(confirmers.decide_status(1, "target is vulnerable", self.markers),
                         "unconfirmed")
        self.assertEqual(confirmers.decide_status(0, "all good", self.markers), "unconfirmed")
        self.assertEqual(confirmers.decide_status(0, "", self.markers), "unconfirmed")


if __name__ == "__main__":
    unittest.main()

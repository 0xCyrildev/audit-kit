"""Claim schema, self-doubt and the three-run manifest contract."""

from __future__ import annotations

import copy
import unittest

from streatham import claims as C
from streatham.errors import ValidationError

from tests.helpers import authz_claim, poc_manifest


class SelfDoubtTests(unittest.TestCase):
    def test_a_concrete_falsifier_passes(self):
        claim = authz_claim()
        C.validate_self_doubt(claim["self_doubt"], claim["hypothesis"], claim["attack_class"])

    def test_generic_self_doubt_is_refused(self):
        claim = authz_claim(self_doubt="This might be wrong but the endpoint looks reachable.")
        with self.assertRaises(ValidationError):
            C.validate_self_doubt(claim["self_doubt"], claim["hypothesis"])

    def test_self_doubt_must_engage_the_hypothesis(self):
        with self.assertRaises(ValidationError):
            C.validate_self_doubt(
                "If the moon is made of cheese, the whole premise fails when the tide comes in.",
                "The order endpoint returns another tenant's invoice by identifier.",
            )

    def test_self_doubt_needs_a_falsifying_condition(self):
        with self.assertRaises(ValidationError):
            C.validate_self_doubt(
                "The order endpoint probably has a tenant scope somewhere in the query path and "
                "the invoice object is therefore not actually reachable by the other caller.",
                "The order endpoint returns another tenant's invoice by identifier.",
            )

    def test_question_is_not_a_hypothesis(self):
        with self.assertRaises(ValidationError):
            C.validate_hypothesis("Does the order endpoint return another tenant's invoice?")


class ClaimSchemaTests(unittest.TestCase):
    def test_minimal_claim_validates(self):
        C.validate_claim(authz_claim())

    def test_reserved_fields_are_refused(self):
        for field, value in (("status", "poc-confirmed"), ("severity", "critical"),
                             ("id", "C-9999"), ("poc", {})):
            claim = authz_claim(**{field: value})
            with self.subTest(field=field):
                with self.assertRaises(ValidationError):
                    C.validate_claim(claim)

    def test_attack_class_is_controlled(self):
        claim = authz_claim(attack_class="made_up_class")
        with self.assertRaises(ValidationError):
            C.validate_claim(claim)

    def test_evidence_must_be_real_references(self):
        with self.assertRaises(ValidationError):
            C.validate_claim(authz_claim(evidence=[]))
        with self.assertRaises(ValidationError):
            C.validate_claim(authz_claim(evidence=[{"kind": "vibes", "ref": "somewhere"}]))

    def test_chain_needs_two_links_and_cross_agent_interactions(self):
        claim = authz_claim(
            claim_type="chain_proposal", links=["C-0001"],
            role_of_each_link=[{"claim_id": "C-0001", "contributes": "state"}],
            base_severities={"C-0001": "low"}, proposed_severity="medium",
            interaction_ids=[], attack_class="",
        )
        with self.assertRaises(ValidationError):
            C.validate_claim(claim)

    def test_compound_needs_two_distinct_constituents(self):
        claim = authz_claim(
            claim_type="compound", constituents=["C-0001", "C-0001"],
            relation="shares a precondition", attack_class="",
        )
        with self.assertRaises(ValidationError):
            C.validate_claim(claim)


class ManifestTests(unittest.TestCase):
    def test_manifest_needs_two_exploits_and_one_control(self):
        claim = authz_claim(id="C-0001")
        manifest = poc_manifest("C-0001")
        C.validate_manifest(manifest, claim)

        one = copy.deepcopy(manifest)
        one["variants"] = [v for v in one["variants"] if v["id"] != "v2"]
        with self.assertRaises(ValidationError):
            C.validate_manifest(one, claim)

        no_control = copy.deepcopy(manifest)
        no_control["variants"] = [v for v in no_control["variants"] if v["id"] != "control"]
        with self.assertRaises(ValidationError):
            C.validate_manifest(no_control, claim)

    def test_control_must_start_with_control_or_negative(self):
        claim = authz_claim(id="C-0001")
        manifest = poc_manifest("C-0001")
        manifest["variants"][-1]["id"] = "looks-good"
        with self.assertRaises(ValidationError):
            C.validate_manifest(manifest, claim)

    def test_duplicate_variants_are_refused(self):
        claim = authz_claim(id="C-0001")
        manifest = poc_manifest("C-0001")
        manifest["variants"][1]["steps"] = copy.deepcopy(manifest["variants"][0]["steps"])
        with self.assertRaises(ValidationError):
            C.validate_manifest(manifest, claim)

    def test_manifest_cannot_escape_the_workspace(self):
        claim = authz_claim(id="C-0001")
        manifest = poc_manifest("C-0001")
        manifest["files"] = {"../escape.py": "x"}
        with self.assertRaises(ValidationError):
            C.validate_manifest(manifest, claim)

    def test_disallowed_binary_is_refused(self):
        claim = authz_claim(id="C-0001")
        manifest = poc_manifest("C-0001")
        manifest["variants"][0]["steps"] = [["curl", "http://example.com"]]
        with self.assertRaises(ValidationError):
            C.validate_manifest(manifest, claim)

    def test_manifest_hash_ignores_extra_prose(self):
        claim = authz_claim(id="C-0001")
        manifest = poc_manifest("C-0001")
        decorated = dict(manifest, notes="agent commentary", owner="someone")
        self.assertEqual(C.manifest_hash(manifest), C.manifest_hash(decorated))


if __name__ == "__main__":
    unittest.main()

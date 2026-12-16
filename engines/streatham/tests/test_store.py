"""The claim store: legal edges, rotation, three-run rule, append-only evidence."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham import claims as C
from streatham.errors import ScopeError, StoreError, TransitionError, ValidationError
from streatham.store import ClaimStore
from streatham.util import append_jsonl

from tests.helpers import (
    authz_claim,
    make_store,
    poc_manifest,
    prepare_rebutted,
    triage_record,
)


class StoreTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "state"
        self.store, self.guard, self.reg = make_store(self.root)

    def submit(self, **overrides):
        return self.store.submit(authz_claim(**overrides), role=self.reg.get("web2.authz"))


class ReadCacheTests(StoreTestCase):
    def test_second_store_append_is_visible_to_the_first(self):
        first = self.submit()
        self.assertEqual(self.store.get(first["id"])["status"], "unverified")
        other = ClaimStore(self.root, "test-001")
        second = other.submit(authz_claim(hypothesis=(
            "The export endpoint streams every tenant's rows because it selects from the "
            "orders table without applying the caller's tenant predicate.")),
            role=self.reg.get("web2.authz"))
        self.assertEqual(self.store.get(second["id"])["claim_type"], "vulnerability")

    def test_own_append_invalidates_the_cache(self):
        first = self.submit()
        _ = self.store.all()
        second = self.submit(hypothesis=(
            "The admin export endpoint returns every wallet's executions because it selects "
            "from the executions table without an owner predicate."))
        ids = [c["id"] for c in self.store.all()]
        self.assertIn(first["id"], ids)
        self.assertIn(second["id"], ids)


class SubmissionTests(StoreTestCase):
    def test_submission_starts_unverified_and_is_recorded(self):
        stored = self.submit()
        self.assertEqual(stored["status"], "unverified")
        self.assertRegex(stored["id"], r"^C-\d{4}$")
        self.assertEqual(self.store.get(stored["id"])["produced_by"], "web2.authz")
        self.assertTrue(self.store.revisions(stored["id"]))

    def test_missing_self_doubt_is_stored_as_a_rejected_hypothesis(self):
        stored = self.submit(self_doubt="This might be wrong but the endpoint is reachable.")
        self.assertEqual(stored["status"], "rejected")
        self.assertEqual(stored["rejection_code"], "missing_self_doubt")
        self.assertTrue(stored["auto_rejected"])
        self.assertEqual(self.store.stats()["rejected"], 1)

    def test_out_of_mandate_is_stored_as_a_rejected_hypothesis(self):
        stored = self.submit(
            attack_class="injection_sql",
            technique="union select",
            hypothesis=(
                "The report sort parameter concatenates user input into the ORDER BY clause, "
                "so a crafted ORDER BY expression returns rows from the users table."
            ),
            self_doubt=(
                "If the sort expression is mapped through a column allowlist, the crafted ORDER "
                "BY is rejected and the users table rows never appear in the report."
            ),
        )
        self.assertEqual(stored["status"], "rejected")
        self.assertEqual(stored["rejection_code"], "out_of_mandate")

    def test_out_of_scope_is_refused_and_not_recorded(self):
        with self.assertRaises(ScopeError):
            self.submit(asset_id="ghost")
        self.assertEqual(self.store.all(), [])

    def test_manifest_uses_the_sandbox_binary_allowlist(self):
        manifest = poc_manifest("placeholder")
        manifest["setup"] = [["bash", "-c", "true"]]
        sandbox_store = ClaimStore(
            Path(self._tmp.name) / "with-bash", "test-001", roles=self.reg,
            allowed_binaries={"python3", "bash"},
        )
        stored = sandbox_store.submit(
            authz_claim(), role=self.reg.get("web2.authz"), manifest=manifest,
        )
        self.assertIn("poc_manifest_sha256", stored["flags"])
        with self.assertRaises(ValidationError):
            self.store.submit(authz_claim(), role=self.reg.get("web2.authz"),
                              manifest=manifest)
        self.assertEqual(self.store.all(), [],
                         "a refused manifest must not leave a half-created claim")
        stored = self.store.submit(authz_claim(), role=self.reg.get("web2.authz"))
        self.assertEqual(stored["id"], "C-0001", "a refused manifest must not burn an id")

    def test_submit_with_manifest_freezes_and_persists_it(self):
        stored = self.store.submit(
            authz_claim(), role=self.reg.get("web2.authz"), manifest=poc_manifest("placeholder"),
        )
        frozen = stored["flags"]["poc_manifest_sha256"]
        manifest = self.store.load_poc(stored["id"])
        self.assertIsNotNone(manifest)
        self.assertEqual(manifest["claim_id"], stored["id"])
        self.assertEqual(C.manifest_hash(manifest), frozen)

    def test_duplicate_claim_is_refused(self):
        self.submit()
        with self.assertRaises(StoreError):
            self.submit()

    def test_reserved_fields_cannot_be_written_by_an_agent(self):
        with self.assertRaises(ValidationError):
            self.store.submit(authz_claim(status="poc-confirmed"),
                              role=self.reg.get("web2.authz"))

    def test_dry_run_claims_are_flagged(self):
        from tests.helpers import engagement
        eng = engagement(dry_run=True)
        store, _guard, reg = make_store(Path(self._tmp.name) / "dry", eng)
        stored = store.submit(authz_claim(), role=reg.get("web2.authz"))
        self.assertTrue(stored.get("flags", {}).get("dry_run"))


class ChallengeTests(StoreTestCase):
    def test_author_may_not_challenge_its_own_claim(self):
        stored = self.submit()
        with self.assertRaises(ValidationError) as ctx:
            self.store.add_challenge(
                stored["id"], challenger="web2.authz", attack_type="missing_evidence",
                argument="The evidence reference does not show the handler at all, so the claim "
                         "rests on an assumption about code nobody has read.",
                basis="reviewed the cited evidence entries and the file list",
            )
        self.assertIn("own claim", str(ctx.exception))

    def test_challenge_moves_to_challenged(self):
        stored = self.submit()
        challenge = self.store.add_challenge(
            stored["id"], challenger="web2.api", attack_type="mitigation_exists",
            argument="A tenant-scoped middleware may run before the handler and rewrite the "
                     "identifier, which would make the substitution impossible.",
            basis="reviewed api/orders.py and the middleware registration order",
        )
        self.assertEqual(self.store.get(stored["id"])["status"], "challenged")
        self.assertEqual(challenge["round"], 1)

    def test_rotation_refuses_the_same_challenger_twice(self):
        stored = self.submit()
        challenge = self.store.add_challenge(
            stored["id"], challenger="web2.api", attack_type="mitigation_exists",
            argument="A tenant-scoped middleware may run before the handler and rewrite the "
                     "identifier, which would make the substitution impossible.",
            basis="reviewed api/orders.py and the middleware registration order",
        )
        self.store.respond(challenge["id"], responder="web2.authz", outcome="rebut",
                           argument="The middleware writes the tenant into the session and the "
                                    "handler ignores it when selecting the order row.")
        with self.assertRaises(ValidationError) as ctx:
            self.store.add_challenge(
                stored["id"], challenger="web2.api", attack_type="missing_evidence",
                argument="The rebuttal cites no line numbers, so the claimed session write is "
                         "still unproven and the original challenge stands.",
                basis="re-read the rebuttal evidence and the middleware source",
            )
        self.assertIn("already challenged", str(ctx.exception))

    def test_only_the_author_may_answer(self):
        stored = self.submit()
        challenge = self.store.add_challenge(
            stored["id"], challenger="web2.api", attack_type="mitigation_exists",
            argument="A tenant-scoped middleware may run before the handler and rewrite the "
                     "identifier, which would make the substitution impossible.",
            basis="reviewed api/orders.py and the middleware registration order",
        )
        with self.assertRaises(ValidationError):
            self.store.respond(challenge["id"], responder="web2.injection", outcome="rebut",
                               argument="I would like to answer on behalf of the author but the "
                                        "store should refuse this because I did not write it.")

    def test_concede_rejects_the_claim(self):
        stored = self.submit()
        challenge = self.store.add_challenge(
            stored["id"], challenger="web2.api", attack_type="mitigation_exists",
            argument="A tenant-scoped middleware may run before the handler and rewrite the "
                     "identifier, which would make the substitution impossible.",
            basis="reviewed api/orders.py and the middleware registration order",
        )
        self.store.respond(
            challenge["id"], responder="web2.authz", outcome="concede",
            argument="The middleware does rewrite the identifier, so the supplied identifier is "
                     "not the one used by the query and the claim cannot stand.",
        )
        claim = self.store.get(stored["id"])
        self.assertEqual(claim["status"], "rejected")
        self.assertEqual(claim["rejection_code"], "precondition_false")


class TriageTests(StoreTestCase):
    def test_confirmation_before_challenge_is_refused(self):
        stored = self.submit()
        with self.assertRaises(TransitionError):
            self.store.triage(triage_record(stored["id"]))

    def test_confirmation_requires_two_distinct_exploit_variants(self):
        claim = prepare_rebutted(self.store, self.reg)
        record = triage_record(claim["id"])
        record["runs"] = [record["runs"][0], record["runs"][2]]
        with self.assertRaises(ValidationError) as ctx:
            self.store.triage(record)
        self.assertIn("two distinct exploit variants", str(ctx.exception))

    def test_confirmation_requires_a_clean_negative_control(self):
        claim = prepare_rebutted(self.store, self.reg)
        record = triage_record(claim["id"])
        record["runs"][2]["control_clean"] = False
        with self.assertRaises(ValidationError) as ctx:
            self.store.triage(record)
        self.assertIn("negative control", str(ctx.exception))

    def test_confirmation_requires_container_isolation(self):
        claim = prepare_rebutted(self.store, self.reg)
        record = triage_record(claim["id"])
        for run in record["runs"]:
            run["isolation"] = "process"
        with self.assertRaises(ValidationError):
            self.store.triage(record)

    def test_happy_path_confirms_and_verifies(self):
        claim = prepare_rebutted(self.store, self.reg)
        stored = self.store.triage(triage_record(claim["id"]))
        self.assertEqual(stored["status"], "poc-confirmed")
        self.assertEqual(stored["severity"], "medium")
        self.assertEqual(self.store.stats()["findings"], 1)
        report = self.store.verify()
        self.assertEqual(report["claims"], 1)
        self.assertEqual(report["challenges"], 1)
        self.assertEqual(report["responses"], 1)

    def test_rejection_needs_a_documented_code(self):
        claim = prepare_rebutted(self.store, self.reg)
        record = triage_record(claim["id"], verdict="rejected")
        record.pop("severity", None)
        record.pop("poc_manifest_sha256", None)
        record.pop("rejection_code", None)
        with self.assertRaises(ValidationError):
            self.store.triage(record)

    def test_rejected_triage_transitions_to_rejected(self):
        claim = prepare_rebutted(self.store, self.reg)
        record = triage_record(claim["id"], verdict="rejected")
        record.pop("severity", None)
        record.pop("poc_manifest_sha256", None)
        record["rejection_code"] = "poc_failed"
        record["reason"] = "Both exploit variants failed against a clean negative control."
        stored = self.store.triage(record)
        self.assertEqual(stored["status"], "rejected")
        self.assertEqual(stored["rejection_code"], "poc_failed")

    def test_a_poC_manifest_may_not_be_swapped_after_submission(self):
        stored = self.submit()
        self.store.attach_poc(stored["id"], "web2.authz", poc_manifest(stored["id"]))
        challenge = self.store.add_challenge(
            stored["id"], challenger="web2.api", attack_type="mitigation_exists",
            argument="A tenant-scoped middleware may run before the handler and rewrite the "
                     "identifier, which would make the substitution impossible.",
            basis="reviewed api/orders.py and the middleware registration order",
        )
        self.store.respond(challenge["id"], responder="web2.authz", outcome="rebut",
                           argument="The middleware writes the tenant into the session and the "
                                    "handler ignores it when selecting the order row.")
        with self.assertRaises(ValidationError) as ctx:
            self.store.triage(triage_record(stored["id"]))
        self.assertIn("not the manifest frozen", str(ctx.exception))


class AppendOnlyTests(StoreTestCase):
    def test_patch_cannot_write_store_owned_fields(self):
        stored = self.submit()
        with self.assertRaises(ValidationError):
            self.store.patch(stored["id"], "web2.authz", {"status": "poc-confirmed"})

    def test_forged_transition_is_refused_by_verify(self):
        stored = self.submit()
        append_jsonl(self.root / "claims.jsonl", {
            "event": "transition", "claim_id": stored["id"], "from": "unverified",
            "to": "poc-confirmed", "kind": "triage", "actor": "triager",
            "at": "2026-01-01T00:00:00Z",
        })
        with self.assertRaises(StoreError):
            self.store.verify()

    def test_corrupt_event_line_is_refused(self):
        self.submit()
        with open(self.root / "claims.jsonl", "a", encoding="utf-8") as fh:
            fh.write("{not json}\n")
        with self.assertRaises(StoreError):
            self.store.verify()


if __name__ == "__main__":
    unittest.main()

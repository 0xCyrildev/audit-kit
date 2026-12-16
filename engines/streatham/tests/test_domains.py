"""The schema and roles cover every supported target family, not just web2."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham import claims as C
from streatham.scope import compute_scope_digest, load_guard
from streatham.store import ClaimStore

from tests.helpers import ROLES, engagement, registry, scope


def domain_engagement() -> dict:
    eng = engagement()
    sc = scope()
    sc["assets"] = [
        {"id": "app", "kind": "web2", "mode": "container", "hosts": [], "in_scope": True,
         "allowed_purposes": ["poc"]},
        {"id": "vault", "kind": "evm", "mode": "fork", "hosts": [], "in_scope": True,
         "allowed_purposes": ["poc", "fuzz", "formal"]},
        {"id": "treasury", "kind": "move", "mode": "local", "hosts": [], "in_scope": True,
         "allowed_purposes": ["poc", "formal"]},
        {"id": "program", "kind": "rust", "mode": "local", "hosts": [], "in_scope": True,
         "allowed_purposes": ["poc", "fuzz"]},
    ]
    eng["scope"] = sc
    eng["authorization"]["scope_sha256"] = compute_scope_digest(sc)
    return eng


def evm_claim() -> dict:
    return {
        "target_component": "vault:withdraw",
        "asset_id": "vault",
        "claim_type": "vulnerability",
        "attack_class": "reentrancy",
        "origin": "specialist",
        "technique": "reentrant fallback before the balance update",
        "hypothesis": (
            "The withdraw function transfers ether before reducing the caller's balance, so a "
            "reentrant fallback can withdraw the same balance repeatedly."
        ),
        "evidence": [{"kind": "code", "ref": "src/Vault.sol:88",
                      "note": "call{value: amount} precedes the balance assignment"}],
        "self_doubt": (
            "If the contract updates the caller's balance before the external transfer, the "
            "reentrant fallback sees a zero balance and the repeated withdrawal reverts."
        ),
        "produced_by": "evm.reentrancy",
    }


def move_claim() -> dict:
    return {
        "target_component": "treasury:withdraw",
        "asset_id": "treasury",
        "claim_type": "vulnerability",
        "attack_class": "object_capability",
        "origin": "specialist",
        "technique": "borrowed capability passed by value",
        "hypothesis": (
            "The treasury withdraw function accepts any TreasuryCap by value and never checks "
            "the capability's owner field, so a caller can pass a borrowed capability and drain "
            "the vault."
        ),
        "evidence": [{"kind": "code", "ref": "sources/treasury.move:120",
                      "note": "withdraw accepts TreasuryCap without an owner check"}],
        "self_doubt": (
            "If the withdraw function checks that the TreasuryCap was issued by the module's own "
            "account, the borrowed capability is rejected and the vault cannot be drained."
        ),
        "produced_by": "move.object",
    }


def rust_claim() -> dict:
    return {
        "target_component": "program:withdraw",
        "asset_id": "program",
        "claim_type": "vulnerability",
        "attack_class": "missing_signer",
        "origin": "specialist",
        "technique": "unsigned authority account",
        "hypothesis": (
            "The withdraw instruction deserializes the authority account but never checks it "
            "signed the transaction, so any account with the right discriminator can authorize "
            "a withdrawal."
        ),
        "evidence": [{"kind": "code", "ref": "programs/vault/src/lib.rs:214",
                      "note": "authority is deserialized; is_signer is never read"}],
        "self_doubt": (
            "If the instruction verifies the authority account is a signer through the account "
            "meta flags, an unsigned authority is rejected before the withdrawal executes."
        ),
        "produced_by": "rust.account",
    }


class DomainTests(unittest.TestCase):
    def test_scope_accepts_every_target_kind(self):
        guard = load_guard(domain_engagement())
        for asset_id in ("app", "vault", "treasury", "program"):
            with self.subTest(asset=asset_id):
                self.assertEqual(guard.require_sandbox(asset_id, "poc").id, asset_id)

    def test_each_domain_claim_validates(self):
        for claim in (evm_claim(), move_claim(), rust_claim()):
            with self.subTest(claim=claim["attack_class"]):
                C.validate_claim(claim)

    def test_store_accepts_them_from_the_matching_roles(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = domain_engagement()
            guard = load_guard(eng)
            reg = registry()
            store = ClaimStore(Path(tmp), eng["id"], scope=guard, roles=reg)
            for claim in (evm_claim(), move_claim(), rust_claim()):
                with self.subTest(claim=claim["attack_class"]):
                    stored = store.submit(claim, role=reg.get(claim["produced_by"]))
                    self.assertEqual(stored["status"], "unverified")
            self.assertEqual(store.stats()["claims"], 3)

    def test_a_role_cannot_claim_outside_its_domain(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = domain_engagement()
            store = ClaimStore(Path(tmp), eng["id"], scope=load_guard(eng), roles=registry())
            claim = evm_claim()
            claim["produced_by"] = "web2.authz"
            stored = store.submit(claim, role=registry().get("web2.authz"))
            self.assertEqual(stored["status"], "rejected")
            self.assertEqual(stored["rejection_code"], "out_of_mandate")

    def test_every_analyst_has_an_attack_class_and_a_claim_type(self):
        reg = registry()
        analysts = list(reg.analysts())
        self.assertEqual(len(analysts), 19)
        for role in analysts:
            with self.subTest(role=role.id):
                self.assertTrue(role.attack_classes, role.id)
                self.assertTrue(set(role.claim_types) & {"vulnerability", "control_observation"})

    def test_the_registry_is_not_empty_and_has_no_duplicate_ids(self):
        ids = [r.id for r in registry().all()]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 22)
        self.assertTrue(all(ROLES.glob("*.json")))


if __name__ == "__main__":
    unittest.main()

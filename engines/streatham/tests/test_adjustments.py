"""Mid-engagement adjustments: signals block the next pass until a real change is logged."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham.adjustments import AdjustmentLedger
from streatham.errors import AdjustmentRequired
from streatham.store import ClaimStore

from tests.helpers import authz_claim, make_store


class AdjustmentTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store, self.guard, self.reg = make_store(Path(self._tmp.name) / "state")
        self.ledger = AdjustmentLedger(self.store, self.reg)
        self.first = self.reject(
            "api:/orders/{id}",
            "The order endpoint returns a foreign invoice for a supplied identifier because the "
            "handler never binds the order to the caller's tenant.",
        )
        self.second = self.reject(
            "api:/invoices/{id}",
            "The invoice endpoint returns a foreign invoice for a supplied identifier because "
            "the handler resolves the object by id without a tenant predicate.",
        )

    def reject(self, component: str, hypothesis: str) -> dict:
        return self.store.submit(
            authz_claim(
                target_component=component,
                hypothesis=hypothesis,
                self_doubt="This might be wrong but the endpoint looks reachable from here.",
            ),
            role=self.reg.get("web2.authz"),
        )

    def valid_change(self) -> dict:
        return {
            "agent_id": "web2.authz",
            "trigger_type": "own_rejection_pattern",
            "source_claim_ids": [self.first["id"], self.second["id"]],
            "pattern_observed": (
                "Both authz_idor claims were rejected because the same object-owner assumption "
                "recurred every time the endpoint was tested without a tenant check."
            ),
            "change": (
                "I will check the object owner against the authenticated caller's tenant before "
                "submitting any authz_idor claim."
            ),
            "applies_from_pass": 2,
            "assumptions_changed": "Assumed authentication implied object authorization.",
        }

    def test_two_rejections_produce_a_signal_and_block_the_next_pass(self):
        signals = self.ledger.signals("web2.authz")
        self.assertEqual(len(signals), 1)
        self.assertEqual(signals[0]["type"], "own_rejection_pattern")
        self.assertEqual(set(signals[0]["source_claim_ids"]),
                         {self.first["id"], self.second["id"]})
        with self.assertRaises(AdjustmentRequired):
            self.ledger.gate("web2.authz", 2)

    def test_a_concrete_adjustment_unblocks_the_pass(self):
        record = self.ledger.propose(**self.valid_change())
        self.assertEqual(record["status"], "proposed")
        self.assertFalse(record["auto_rejected"])
        self.ledger.gate("web2.authz", 2)
        # applies_from_pass=2 means it does not cover pass 1.
        with self.assertRaises(AdjustmentRequired):
            self.ledger.gate("web2.authz", 1)

    def test_generic_pattern_is_auto_rejected(self):
        spec = self.valid_change()
        spec["pattern_observed"] = "I need to try harder because the last two attempts were bad."
        record = self.ledger.propose(**spec)
        self.assertEqual(record["status"], "rejected")
        self.assertTrue(record["auto_rejected"])
        self.assertIn("generic", record["rejection_reason"])

    def test_one_rejection_is_not_a_pattern(self):
        spec = self.valid_change()
        spec["source_claim_ids"] = [self.first["id"]]
        record = self.ledger.propose(**spec)
        self.assertEqual(record["status"], "rejected")
        self.assertIn("noise", record["rejection_reason"])

    def test_change_may_not_expand_scope(self):
        spec = self.valid_change()
        spec["change"] = (
            "I will expand scope to include the production host and check the same endpoint "
            "directly against that live system."
        )
        record = self.ledger.propose(**spec)
        self.assertEqual(record["status"], "rejected")
        self.assertIn("policy violation", record["rejection_reason"])

    def test_review_accepts_an_applied_change(self):
        record = self.ledger.propose(**self.valid_change())
        self.store.submit(
            authz_claim(
                target_component="api:/refunds/{id}",
                hypothesis=(
                    "The refund endpoint returns another tenant's refund because the handler "
                    "selects by refund id without checking the caller's tenant."
                ),
                adjustment_id=record["id"],
                **{"pass": 2},
            ),
            role=self.reg.get("web2.authz"),
        )
        review = self.ledger.review_all("triager")
        info = review["agents"]["web2.authz"]
        self.assertEqual(info["accepted"], 1)
        self.assertEqual(info["rejected"], 0)
        self.assertEqual(info["credibility_marks"], 0)
        self.assertEqual(self.ledger.all()[0]["status"], "accepted")

    def test_review_leaves_an_unapplied_change_open_without_a_mark(self):
        self.ledger.propose(**self.valid_change())
        review = self.ledger.review_all("triager")
        info = review["agents"]["web2.authz"]
        self.assertEqual(info["accepted"], 0)
        self.assertEqual(info["credibility_marks"], 0)
        self.assertEqual(self.ledger.all()[0]["status"], "proposed")


if __name__ == "__main__":
    unittest.main()

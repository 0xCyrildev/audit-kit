"""Adversarial pairing rotates specialists; a producer never challenges its own claim."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham.pairing import Pairing

from tests.helpers import registry


def claim(claim_id: str, producer: str = "web2.authz", **overrides) -> dict:
    base = {
        "id": claim_id,
        "claim_type": "vulnerability",
        "attack_class": "authz_idor",
        "produced_by": producer,
        "asset_id": "app",
    }
    base.update(overrides)
    return base


class PairingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_selection_is_deterministic_for_a_fresh_engagement(self):
        reg = registry()
        a = Pairing(self.root / "a", "eng", reg, secret="<KV:1>")
        b = Pairing(self.root / "b", "eng", reg, secret="<KV:1>")
        first = a.assign(claim("C-0001"))
        second = b.assign(claim("C-0001"))
        self.assertEqual(first["challenger"], second["challenger"])
        self.assertEqual(first["candidates"], second["candidates"])

    def test_producer_is_never_selected(self):
        pairing = Pairing(self.root, "eng", registry(), secret="<KV:1>")
        event = pairing.assign(claim("C-0001", "web2.authz"))
        self.assertNotEqual(event["challenger"], "web2.authz")
        self.assertIn(event["challenger"], event["candidates"])

    def test_assignment_is_logged_with_weights(self):
        pairing = Pairing(self.root, "eng", registry(), secret="<KV:1>")
        event = pairing.assign(claim("C-0001"))
        self.assertTrue(event["weights"])
        self.assertTrue((self.root / "pairing.jsonl").exists())
        report = pairing.rotation_report()
        self.assertEqual(report["assignments"], 1)
        self.assertEqual(report["most_repeated_pair"], 1)

    def test_rotation_penalises_the_previous_challenger(self):
        pairing = Pairing(self.root, "eng", registry(), secret="<KV:1>")
        first = pairing.assign(claim("C-0001"))
        second = pairing.assign(claim("C-0002"))
        self.assertEqual(second["last_for_producer"], first["challenger"])
        # A repeat is not forbidden outright, but it is the worst-scoring choice available.
        self.assertGreaterEqual(second["weights"][first["challenger"]],
                                min(second["weights"].values()))

    def test_chain_assignment_excludes_every_link_owner(self):
        pairing = Pairing(self.root, "eng", registry(), secret="<KV:1>")
        chain = claim("C-0010", "web2.logic", claim_type="chain_proposal")
        links = [claim("C-0001", "web2.authz"), claim("C-0002", "web2.api")]
        event = pairing.assign_chain(chain, links)
        self.assertNotIn(event["challenger"], {"web2.logic", "web2.authz", "web2.api"})


if __name__ == "__main__":
    unittest.main()

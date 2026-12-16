"""A sweep finds every instance of a construct; it never classifies one.

The calibration rule is the important part: if the sweep cannot find the site the origin claim
already cites, its silence about other sites means nothing. These tests pin calibration, the
"everything starts unclassified" contract, and that applying a sweep only adds list items.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham import properties as P
from streatham import variants
from streatham.orchestrator import Orchestrator
from streatham.surface import build_manifest
from streatham.util import write_json

from tests.helpers import authz_claim, engagement

REPO = Path(__file__).resolve().parents[1]


def _orch(tmp: Path) -> Orchestrator:
    target = tmp / "target"
    (target / "api").mkdir(parents=True)
    (target / "api" / "orders.py").write_text(
        "def get_order(order_id):\n"
        "    return db.get(order_id)\n"
        "\n"
        "def get_invoice(invoice_id):\n"
        "    return db.get(invoice_id)\n",
        encoding="utf-8",
    )
    (target / "api" / "safe.py").write_text(
        "def get_user(user_id):\n    return cache.get(user_id)\n", encoding="utf-8"
    )
    (target / "README.md").write_text(
        "# shop\n\nThe server must never return an order that belongs to another user.\n",
        encoding="utf-8",
    )
    eng = engagement(agents=["web2.authz"], metadata={"target_root": str(target)})
    orch = Orchestrator(eng, home=REPO, state_root=tmp / "state")
    write_json(orch.root / "target_manifest.json", build_manifest(target))
    P.write_statement(
        orch.root,
        "No caller may read another user's order, and every request must be authorized "
        "against the session identity the server issued.",
    )
    return orch


def _claim(orch, ref: str = "api/orders.py:2") -> dict:
    stored = orch.store.submit(
        authz_claim(produced_by="web2.authz",
                    evidence=[{"kind": "code", "ref": ref,
                               "note": "object is loaded by the supplied identifier"}]),
        role=orch.roles.get("web2.authz"),
    )
    return orch.store.get(stored["id"])


class VariantTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.orch = _orch(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def test_occurrences_are_file_and_line_precise(self):
        files = ["api/orders.py", "api/safe.py"]
        hits = variants.occurrences(self.orch.target_root, r"db\.get\(", files)
        self.assertEqual([(hit["path"], hit["line"]) for hit in hits],
                         [("api/orders.py", 2), ("api/orders.py", 5)])

    def test_a_sweep_that_misses_the_origin_site_is_uncalibrated(self):
        claim = _claim(self.orch, ref="api/safe.py:2")
        result = variants.run(self.orch, r"db\.get\(", claim_id=claim["id"])
        self.assertFalse(result["calibrated"])
        text = Path(result["sweep"]).read_text(encoding="utf-8")
        self.assertIn("**Calibrated**: no", text)
        self.assertEqual(text.count("| unclassified |"), 2)

    def test_a_calibrated_sweep_names_the_origin_and_classifies_nothing(self):
        claim = _claim(self.orch, ref="api/orders.py:2")
        result = variants.run(self.orch, r"db\.get\(", claim_id=claim["id"])
        self.assertTrue(result["calibrated"])
        text = Path(result["sweep"]).read_text(encoding="utf-8")
        self.assertIn(claim["id"], text)
        self.assertIn("`api/orders.py:2`", text)
        self.assertNotIn("safe", text.split("Every site starts unclassified")[0])

    def test_apply_adds_one_code_item_per_hit(self):
        result = variants.run(self.orch, r"db\.get\(", apply=True)
        self.assertEqual(len(result["added_items"]), 2)
        by_id = P.by_id(self.orch.root)
        for item_id in result["added_items"]:
            item = by_id[item_id]
            self.assertEqual(item["list"], "code_location")
            self.assertTrue((self.orch.target_root / item["path"]).is_file())

    def test_a_sweep_needs_a_construct_and_a_target(self):
        with self.assertRaises(ValueError):
            variants.run(self.orch, "x")
        self.orch.target_root = None
        with self.assertRaises(ValueError):
            variants.run(self.orch, "db.get")


if __name__ == "__main__":
    unittest.main()

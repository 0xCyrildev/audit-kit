"""Enumeration builds the four lists from material the harness can cite.

The point of a list is that a human can see its gaps. These tests pin that every generated item
respects its floor, carries its source, and points at code or text that actually exists: an
enumerator that invents an item spends an auditor's budget on nothing.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham import enumerate as E
from streatham import properties as P
from streatham.knowledge import KnowledgeBase
from streatham.surface import build_manifest

REPO = Path(__file__).resolve().parents[1]
KNOWLEDGE = REPO / "knowledge"


def _tree(root: Path) -> None:
    (root / "api" / "src" / "routes").mkdir(parents=True)
    (root / "api" / "src" / "routes" / "orders.ts").write_text(
        "export async function getOrder(req, res) {\n"
        "  const order = await db.order.findUnique({ where: { id: req.params.id } });\n"
        "  res.json(order);\n"
        "}\n"
        "router.post('/orders', createOrder);\n",
        encoding="utf-8",
    )
    (root / "api" / "src" / "sign.ts").write_text(
        "export function signSession(email: string) {\n"
        "  return jwt.sign({ email }, process.env.SESSION_SECRET);\n"
        "}\n",
        encoding="utf-8",
    )
    (root / "api" / "src" / "orders.test.ts").write_text(
        "export function getOrder() { return 1; }\n", encoding="utf-8"
    )
    (root / "docs").mkdir()
    (root / "README.md").write_text(
        "# shop-api\n\n"
        "The server must never return an order that belongs to another user.\n"
        "Every request must carry a session token issued by the login route.\n"
        "Colour is blue.\n",
        encoding="utf-8",
    )
    (root / "docs" / "design.md").write_text(
        "## Authorization\n\n"
        "An order is always authorized against the session's user id, not against a body field.\n",
        encoding="utf-8",
    )


class EnumerateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb = KnowledgeBase(KNOWLEDGE)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.root = base / "state"
        self.target = base / "target"
        self.target.mkdir()
        _tree(self.target)
        self.manifest = build_manifest(self.target)
        P.write_statement(
            self.root,
            "No caller may read another user's order, and every request must be authorized "
            "against the session identity the server issued.",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_property_list_is_mechanism_level_and_sourced(self):
        result = E.run(self.root, "property", kb=self.kb,
                       assets=[{"id": "api", "kind": "web2"}],
                       languages={"typescript"}, statement=P.read_statement(self.root))
        self.assertGreater(result["stored"], 0)
        self.assertEqual(result["refused"], [])
        for item in P.load(self.root):
            self.assertEqual(item["list"], "property")
            self.assertLessEqual(len(item["text"].split()), 45)
            self.assertTrue(item["source"].startswith(("checklist:", "asset-kind:")))
            self.assertIsNone(P._floor_problem("property", item["text"], None, None, None))

    def test_failure_modes_come_from_vectors_and_the_attack_vocabulary(self):
        result = E.run(self.root, "failure_mode", kb=self.kb, languages={"typescript"})
        self.assertGreater(result["stored"], 10)
        items = P.load(self.root)
        sources = {item["source"].split(":", 1)[0] for item in items}
        self.assertIn("vector", sources)
        self.assertIn("attack-class", sources)
        for item in items:
            self.assertEqual(item["list"], "failure_mode")
            self.assertTrue(1 <= item["risk"] <= 5)
            self.assertGreaterEqual(len(item["text"].split()), 2)

    def test_code_locations_resolve_and_test_files_are_skipped(self):
        result = E.run(self.root, "code_location", manifest=self.manifest,
                       target_root=self.target)
        self.assertGreater(result["stored"], 0)
        items = P.load(self.root)
        paths = {item["path"] for item in items}
        self.assertIn("api/src/routes/orders.ts", paths)
        self.assertNotIn("api/src/orders.test.ts", paths)
        for item in items:
            source = self.target / item["path"]
            self.assertTrue(source.is_file(), item["path"])
            if item.get("symbol"):
                self.assertIn(item["symbol"], source.read_text(encoding="utf-8"))

    def test_spec_statements_are_quoted_verbatim(self):
        result = E.run(self.root, "spec_statement", manifest=self.manifest,
                       target_root=self.target)
        self.assertGreater(result["stored"], 0)
        body = " ".join((self.target / "README.md").read_text(encoding="utf-8").split())
        for item in P.load(self.root):
            if item["doc"] == "README.md":
                self.assertIn(item["quote"], body)
            self.assertGreaterEqual(len(item["quote"]), 40)

    def test_rerun_is_idempotent(self):
        first = E.run(self.root, "failure_mode", kb=self.kb, languages={"typescript"})
        second = E.run(self.root, "failure_mode", kb=self.kb, languages={"typescript"})
        self.assertEqual(second["stored"], 0)
        self.assertEqual(len(P.load(self.root)), first["stored"])

    def test_unknown_list_is_refused(self):
        with self.assertRaises(ValueError):
            E.run(self.root, "wishlist")

    def test_failure_modes_without_a_corpus_still_cover_the_vocabulary(self):
        result = E.run(self.root, "failure_mode", kb=None, languages={"typescript"})
        self.assertGreater(result["stored"], 20)
        classes = {item["attack_class"] for item in P.load(self.root)}
        self.assertIn("authz_idor", classes)
        self.assertIn("ssrf", classes)


if __name__ == "__main__":
    unittest.main()

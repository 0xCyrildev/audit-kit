"""The vendored knowledge corpus is data, and it must behave like data.

These tests pin the properties Streatham relies on: the corpus parses deterministically, a role
gets a small relevant slice rather than the whole corpus, unknown citations are refused rather
than silently ignored, the tool catalog never exposes intrusive tools by default, and coverage
distinguishes "tested and rejected" from "nobody looked".
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham.errors import ValidationError
from streatham.knowledge import KnowledgeBase

from tests.helpers import ROLES, make_store, registry

REPO = Path(__file__).resolve().parents[1]
KNOWLEDGE = REPO / "knowledge"


class KnowledgeLoadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb = KnowledgeBase(KNOWLEDGE)

    def test_corpus_counts(self):
        counts = self.kb.counts()
        self.assertEqual(counts["checklists"], 20)
        self.assertEqual(counts["checklist_items"], 1346)
        self.assertEqual(counts["vectors"], 131)
        self.assertEqual(counts["tools"], 51)

    def test_digest_is_deterministic(self):
        again = KnowledgeBase(KNOWLEDGE)
        self.assertEqual(self.kb.digest, again.digest)
        self.assertEqual(len(again.digest), 64)

    def test_items_are_unique_and_typed(self):
        ids = [item.id for item in self.kb.items.values()]
        self.assertEqual(len(ids), len(set(ids)))
        item = self.kb.item("BE-077")
        self.assertEqual(item.checklist, "09")
        self.assertIn("IDOR", item.section)
        self.assertGreaterEqual(item.severity, 1)
        self.assertLessEqual(item.severity, 10)

    def test_vectors_carry_frontmatter(self):
        vector = self.kb.vector(38)
        self.assertEqual(vector.title, "IDOR (Insecure Direct Object Reference)")
        self.assertEqual(vector.category, "backend")
        self.assertIn("authz_idor", vector.attack_classes)
        with self.assertRaises(ValidationError):
            self.kb.vector(9999)

    def test_unknown_item_is_refused(self):
        with self.assertRaises(ValidationError):
            self.kb.item("ZZ-999")

    def test_snapshot_names_checklists(self):
        snap = self.kb.snapshot()
        self.assertEqual(snap["corpus_sha256"], self.kb.digest)
        self.assertIn("09", snap["checklists"])


class KnowledgeSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb = KnowledgeBase(KNOWLEDGE)
        cls.roles = registry()

    def test_role_slice_is_small_and_deterministic(self):
        role = self.roles.get("web2.authz")
        first = self.kb.knowledge_for_role(role)
        second = self.kb.knowledge_for_role(role)
        self.assertEqual(first, second)
        self.assertLessEqual(len(first["checklist_items"]), 12)
        self.assertLessEqual(len(first["vectors"]), 6)
        self.assertLess(len(first["checklist_items"]), len(self.kb.items))

    def test_selection_respects_domain_checklists(self):
        role = self.roles.get("web2.authz")
        for item in self.kb.checklist_items_for_role(role):
            self.assertIn(item.checklist, ("08", "09", "10", "11", "12", "13", "14", "15",
                                           "16", "17", "18"))

    def test_vectors_are_relevant_or_fall_back_by_category(self):
        for role_id in ("web2.authz", "rust.account", "evm.reentrancy", "cross.formal"):
            role = self.roles.get(role_id)
            vectors = self.kb.vectors_for_role(role)
            self.assertTrue(vectors, role_id)
            per_category = {}
            for vector in vectors:
                per_category[vector.category] = per_category.get(vector.category, 0) + 1
            self.assertLessEqual(max(per_category.values()), 2)
            severities = [(-v.severity, v.id) for v in vectors]
            self.assertEqual(severities, sorted(severities))

    def test_every_role_gets_a_non_empty_slice(self):
        for role in self.roles.analysts():
            slice_ = self.kb.knowledge_for_role(role)
            self.assertTrue(slice_["checklist_items"], role.id)
            self.assertTrue(slice_["vectors"], role.id)

    def test_languages_prune_absent_checklist_families(self):
        role = self.roles.get("web2.authz")
        full = self.kb.checklist_items_for_role(role, limit=50)
        self.assertTrue({item.checklist for item in full})

        ts_only = self.kb.checklist_items_for_role(role, limit=50, languages={"typescript"})
        self.assertTrue(ts_only)
        self.assertEqual({i.checklist for i in ts_only} & {"01", "14"}, set())

        rust_only = self.kb.checklist_items_for_role(role, limit=50, languages={"rust"})
        self.assertEqual({i.checklist for i in rust_only} & {"08", "14"}, set())

        unknown = self.kb.checklist_items_for_role(role, limit=50, languages={"cobol"})
        self.assertEqual({i.checklist for i in unknown} & {"01", "08", "14"}, set())

    def test_tool_catalog_is_safe_by_default(self):
        role = self.roles.get("web2.infra")
        safe = self.kb.tools_for_role(role, limit=50)
        self.assertTrue(safe)
        self.assertTrue(all(tool.safe for tool in safe))
        with_intrusive = self.kb.tools_for_role(role, limit=50, include_intrusive=True)
        self.assertGreaterEqual(len(with_intrusive), len(safe))

    def test_references_follow_role_terms(self):
        for role_id in ("web2.authz", "rust.account", "evm.reentrancy", "cross.formal"):
            role = self.roles.get(role_id)
            refs = self.kb.references_for_role(role)
            self.assertTrue(refs, role_id)
            self.assertEqual(len({r.title for r in refs}), len(refs))
            self.assertTrue(all(r.path.endswith(".md") for r in refs))

    def test_search_covers_every_kind(self):
        hits = self.kb.search("idor", kind="all", limit=50)
        kinds = {h["kind"] for h in hits}
        self.assertIn("checklist", kinds)
        self.assertIn("vector", kinds)
        self.assertEqual(self.kb.search(""), [])
        only_tools = self.kb.search("nmap", kind="tool")
        self.assertTrue(only_tools)
        self.assertTrue(all(h["kind"] == "tool" for h in only_tools))


class KnowledgePlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb = KnowledgeBase(KNOWLEDGE)
        cls.roles = registry()

    def test_plan_assigns_each_selected_item_one_role(self):
        roles = [self.roles.get("web2.authz"), self.roles.get("web2.api")]
        plan = self.kb.plan(roles)
        self.assertEqual(set(plan["roles"]), {"web2.authz", "web2.api"})
        for item_id, meta in plan["items"].items():
            self.assertEqual(self.kb.item(item_id).text, meta["text"])
            self.assertIn(meta["role"], plan["roles"])

    def test_coverage_is_untested_without_citations(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, _guard, _reg = make_store(Path(tmp))
            plan = self.kb.plan([self.roles.get("web2.authz")])
            coverage = self.kb.coverage(store, plan)
            self.assertEqual(coverage["total_resolved"], 0)
            self.assertEqual(coverage["items"]["counts"]["untested"], coverage["items"]["planned"])

    def test_coverage_marks_cited_claim_as_in_progress(self):
        from tests.helpers import authz_claim

        with tempfile.TemporaryDirectory() as tmp:
            store, _guard, reg = make_store(Path(tmp), knowledge=self.kb)
            plan = self.kb.plan([reg.get("web2.authz")])
            stored = store.submit(authz_claim(checklist_items=["BE-077"], vectors=[38]),
                                  role=reg.get("web2.authz"))
            self.assertEqual(stored["status"], "unverified")
            coverage = self.kb.coverage(store, plan)
            item_counts = coverage["items"]["counts"]
            if "BE-077" in plan["items"]:
                self.assertEqual(item_counts["in-progress"], 1)
                self.assertEqual(item_counts["untested"], coverage["items"]["planned"] - 1)

    def test_unknown_citation_is_refused_by_the_store(self):
        from tests.helpers import authz_claim

        with tempfile.TemporaryDirectory() as tmp:
            store, _guard, reg = make_store(Path(tmp), knowledge=self.kb)
            with self.assertRaises(ValidationError):
                store.submit(authz_claim(checklist_items=["ZZ-999"]), role=reg.get("web2.authz"))
            with self.assertRaises(ValidationError):
                store.submit(authz_claim(vectors=[9999]), role=reg.get("web2.authz"))
            with self.assertRaises(ValidationError):
                store.submit(authz_claim(checklist_items=["BE-077"] * 51),
                             role=reg.get("web2.authz"))


class PlannerTests(unittest.TestCase):
    def test_planner_is_read_only_and_orders_mandatory_steps(self):
        from streatham import planner
        from streatham.orchestrator import Orchestrator

        from tests.helpers import engagement

        with tempfile.TemporaryDirectory() as tmp:
            orch = Orchestrator(engagement(dry_run=True), home=REPO, dry_run=True,
                                state_root=Path(tmp) / "state")
            orch.preflight()
            pairing = orch.store.root / "pairing.jsonl"
            before = pairing.read_text() if pairing.exists() else ""
            plan = planner.next_actions(orch)
            after = pairing.read_text() if pairing.exists() else ""
            self.assertEqual(before, after, "planning must not assign challengers")
            self.assertIn("next", plan)
            self.assertIsNotNone(plan["coverage_resolved"])
            self.assertTrue(plan["exploration"])
            priorities = [row["priority"] for row in plan["next"]]
            self.assertEqual(priorities, sorted(priorities))
            self.assertIsNone(plan["surface"])

    def test_planner_reports_the_target_surface(self):
        from streatham import planner
        from streatham.orchestrator import Orchestrator
        from streatham.util import write_json

        from tests.helpers import engagement

        with tempfile.TemporaryDirectory() as tmp:
            orch = Orchestrator(engagement(dry_run=True), home=REPO, dry_run=True,
                                state_root=Path(tmp) / "state")
            orch.preflight()
            write_json(orch.root / "target_manifest.json", {
                "root": "/target",
                "files": [
                    {"id": "file:api/a.ts", "type": "file", "label": "api/a.ts",
                     "scope": "unknown", "props": {"lang": "typescript", "module": "api"},
                     "source_tool": "surface"},
                    {"id": "file:app/b.ts", "type": "file", "label": "app/b.ts",
                     "scope": "unknown", "props": {"lang": "typescript", "module": "app"},
                     "source_tool": "surface"},
                    {"id": "file:api/c.ts", "type": "file", "label": "api/c.ts",
                     "scope": "unknown", "props": {"lang": "typescript", "module": "api"},
                     "source_tool": "surface"},
                ],
                "counts": {"files": 3},
            })
            plan = planner.next_actions(orch)
            self.assertEqual(plan["surface"]["files"], 3)
            self.assertEqual(plan["surface"]["cited_files"], 0)
            self.assertEqual(plan["surface"]["modules"]["api"], {"files": 2, "cited": 0, "reviewed": 0})
            explore = [row["module"] for row in plan["next"] if row["action"] == "explore"]
            self.assertEqual(explore, ["api", "app"])  # bigger module first
            self.assertEqual(plan["surface"]["by_lang"], {})


if __name__ == "__main__":
    unittest.main()

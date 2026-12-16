"""The surface manifest is an inventory: it grants no scope and executes nothing."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham.errors import ValidationError
from streatham.surface import (
    build_manifest, cited_files, diff_manifests, merge, module_coverage,
    record_review, reviewed_paths,
)


def _tree(root: Path) -> None:
    (root / "api" / "src").mkdir(parents=True)
    (root / "app").mkdir()
    (root / "node_modules" / "dep").mkdir(parents=True)
    (root / "api" / "src" / "orders.ts").write_text("export const a = 1;\n" * 5, encoding="utf-8")
    (root / "api" / "src" / "vault.rs").write_text("fn main() {}\n", encoding="utf-8")
    (root / "app" / "page.tsx").write_text("export default function Page() {}\n", encoding="utf-8")
    (root / "README.md").write_text("# hi\n", encoding="utf-8")
    (root / "logo.png").write_bytes(b"\x89PNG\r\n")
    (root / "node_modules" / "dep" / "index.js").write_text("x\n", encoding="utf-8")
    (root / ".hidden").mkdir()
    (root / ".hidden" / "secret.ts").write_text("x\n", encoding="utf-8")


class SurfaceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _tree(self.root)
        self.manifest = build_manifest(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_walks_known_languages_and_skips_vendored_and_hidden_dirs(self):
        labels = {node["label"] for node in self.manifest["files"]}
        self.assertEqual(labels, {"api/src/orders.ts", "api/src/vault.rs",
                                  "app/page.tsx", "README.md"})
        self.assertNotIn("logo.png", labels)
        self.assertEqual(self.manifest["counts"]["source_files"], 3)

    def test_nodes_are_scope_unknown_and_graph_shaped(self):
        for node in self.manifest["files"]:
            self.assertEqual(node["id"], "file:" + node["label"])
            self.assertEqual(node["type"], "file")
            self.assertEqual(node["scope"], "unknown")
            self.assertEqual(node["source_tool"], "surface")
            for key in ("lang", "bytes", "module", "sha256"):
                self.assertIn(key, node["props"])

    def test_counts_by_language_and_module(self):
        counts = self.manifest["counts"]
        self.assertEqual(counts["by_lang"], {"markdown": 1, "rust": 1, "typescript": 2})
        self.assertEqual(counts["by_module"]["api"]["files"], 2)
        self.assertEqual(counts["by_module"]["."]["files"], 1)  # README.md
        self.assertEqual(counts["by_module"]["app"]["source_files"], 1)

    def test_hashes_can_be_skipped(self):
        light = build_manifest(self.root, with_hashes=False)
        self.assertNotIn("sha256", light["files"][0]["props"])

    def test_merge_is_idempotent(self):
        parsed = {"nodes": [{"id": "host:10.0.0.5", "type": "host", "label": "10.0.0.5",
                             "scope": "unknown", "props": {}, "source_tool": "nmap"}],
                  "edges": [{"source": "service:10.0.0.5:443", "target": "host:10.0.0.5",
                             "rel": "runs-on"}]}
        merge(self.manifest, parsed)
        merge(self.manifest, parsed)
        ids = [node["id"] for node in self.manifest["files"]]
        self.assertEqual(ids.count("host:10.0.0.5"), 1)
        self.assertEqual(len(self.manifest["edges"]), 1)

    def test_cited_files_reads_path_and_line_refs(self):
        cited = cited_files(self.manifest, ["api/src/orders.ts:12", "./app/page.tsx",
                                            "api/missing.ts:3", "https://example.com/x.ts"])
        self.assertEqual(cited, {"api/src/orders.ts", "app/page.tsx"})

    def test_module_coverage_counts_cited_files(self):
        cov = module_coverage(self.manifest, ["api/src/orders.ts:12", "app/page.tsx"])
        self.assertEqual(cov["cited_files"], 2)
        self.assertEqual(cov["modules"]["api"], {"files": 2, "cited": 1, "reviewed": 0})
        self.assertEqual(cov["modules"]["app"], {"files": 1, "cited": 1, "reviewed": 0})
        self.assertEqual(cov["modules"]["."], {"files": 1, "cited": 0, "reviewed": 0})

    def test_diff_manifests_names_added_removed_and_changed(self):
        old = {"files": [{"label": "api/src/orders.ts", "props": {"sha256": "aaa"}},
                         {"label": "api/src/gone.ts", "props": {"sha256": "bbb"}}]}
        new = {"files": [{"label": "api/src/orders.ts", "props": {"sha256": "ccc"}},
                         {"label": "app/new.tsx", "props": {"sha256": "ddd"}}]}
        diff = diff_manifests(old, new)
        self.assertEqual(diff["added"], ["app/new.tsx"])
        self.assertEqual(diff["removed"], ["api/src/gone.ts"])
        self.assertEqual(diff["changed"], ["api/src/orders.ts"])
        self.assertEqual(diff["counts"]["unchanged"], 0)

    def test_review_ledger_records_expanded_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            record = record_review(root, role="web2.api", paths=["api/src"],
                                   note="read every orders handler; the tenant predicate is present",
                                   manifest=self.manifest)
            self.assertEqual(record["paths"], ["api/src/orders.ts", "api/src/vault.rs"])
            self.assertEqual(reviewed_paths(root), set(record["paths"]))
            self.assertEqual(reviewed_paths(root / "elsewhere"), set())

    def test_review_refuses_unknown_path_and_thin_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValidationError):
                record_review(root, role="web2.api", paths=["api/nope.ts"],
                              note="a note long enough to pass", manifest=self.manifest)
            with self.assertRaises(ValidationError):
                record_review(root, role="web2.api", paths=["api/src/orders.ts"],
                              note="short", manifest=self.manifest)

    def test_module_coverage_includes_reviewed(self):
        cov = module_coverage(self.manifest, [], reviewed={"api/src/vault.rs"})
        self.assertEqual(cov["reviewed_files"], 1)
        self.assertEqual(cov["touched_files"], 1)
        self.assertEqual(cov["modules"]["api"]["reviewed"], 1)
        self.assertEqual(cov["modules"]["api"]["cited"], 0)

    def test_missing_root_is_refused(self):
        with self.assertRaises(ValueError):
            build_manifest(self.root / "does-not-exist")


if __name__ == "__main__":
    unittest.main()

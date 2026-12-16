"""The engagement graph is a projection: only recorded relations, never a new state."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from streatham.dryrun import run_scenario
from streatham.graph import build_graph, graph_json, to_dot
from streatham.scope import load_guard
from streatham.store import ClaimStore
from streatham.util import sha256_file

from tests.helpers import REPO

SCENARIO = REPO / "config" / "scenarios" / "dryrun_web2.json"


class GraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls._tmp.name) / "state"
        cls.result = run_scenario(SCENARIO, REPO, cls.out)
        scenario = json.loads(SCENARIO.read_text(encoding="utf-8"))
        guard = load_guard(scenario["engagement"], dry_run=True)
        cls.store = ClaimStore(cls.out, scenario["engagement"]["id"], scope=guard, roles=None)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_report_writes_the_graph(self):
        path = self.out / "engagement_graph.json"
        self.assertTrue(path.exists())
        graph = json.loads(path.read_text(encoding="utf-8"))
        self.assertGreater(graph["counts"]["nodes"], 0)
        self.assertGreater(graph["counts"]["edges"], 0)

    def test_every_edge_endpoint_is_a_node(self):
        graph = build_graph(self.store)
        ids = {node["id"] for node in graph["nodes"]}
        for edge in graph["edges"]:
            with self.subTest(edge=edge):
                self.assertIn(edge["from"], ids)
                self.assertIn(edge["to"], ids)

    def test_chain_and_interaction_relations_are_present(self):
        graph = build_graph(self.store)
        relations = {edge["relation"] for edge in graph["edges"]}
        self.assertIn("chain-link", relations)
        self.assertIn("chain-order", relations)
        self.assertIn("raised-interaction", relations)
        interactions = [n for n in graph["nodes"] if n["kind"] == "interaction"]
        self.assertTrue(interactions)
        self.assertTrue(all(n["status"] == "answered" for n in interactions))

    def test_projection_is_deterministic_and_read_only(self):
        claims_path = self.out / "claims.jsonl"
        before = sha256_file(claims_path)
        first = build_graph(self.store)
        second = build_graph(self.store)
        self.assertEqual(first["nodes"], second["nodes"])
        self.assertEqual(first["edges"], second["edges"])
        self.assertEqual(before, sha256_file(claims_path))

    def test_serialisations(self):
        graph = build_graph(self.store)
        self.assertEqual(json.loads(graph_json(graph))["nodes"], graph["nodes"])
        dot = to_dot(graph)
        self.assertTrue(dot.startswith("digraph engagement {"))
        self.assertTrue(dot.endswith("}\n"))
        for node in graph["nodes"]:
            self.assertIn(f'"{node["id"]}"', dot)


if __name__ == "__main__":
    unittest.main()

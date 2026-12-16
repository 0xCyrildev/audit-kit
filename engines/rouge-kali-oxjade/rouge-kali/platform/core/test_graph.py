"""Unit tests for the Engagement Graph core (CONTRACT.md Section 1).

Run from the agentic-platform directory:

    python3 -m unittest core.test_graph
"""

import os
import tempfile
import unittest

from core.graph import Graph
from core.schema import (
    NODE_TYPES,
    EDGE_RELS,
    FINDING_STATUS,
    SEVERITIES,
    make_id,
)

SAMPLE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "examples",
    "sample-graph.json",
)


class TestSchema(unittest.TestCase):
    def test_make_id_basic(self):
        self.assertEqual(make_id("host", "10.0.0.5"), "host:10.0.0.5")

    def test_make_id_multi_part_stringifies(self):
        # ints (e.g. ports) should be coerced to strings
        self.assertEqual(make_id("service", "10.0.0.5", 443), "service:10.0.0.5:443")

    def test_constants_present(self):
        self.assertIn("finding", NODE_TYPES)
        self.assertIn("chains-to", EDGE_RELS)
        self.assertIn("confirmed", FINDING_STATUS)
        self.assertIn("critical", SEVERITIES)


class TestUpsert(unittest.TestCase):
    def test_upsert_requires_id_and_type(self):
        g = Graph(target="t")
        with self.assertRaises(ValueError):
            g.upsert_node({"type": "host"})          # no id
        with self.assertRaises(ValueError):
            g.upsert_node({"id": "host:1.2.3.4"})     # no type

    def test_upsert_fills_first_seen(self):
        g = Graph(target="t")
        node = g.upsert_node({"id": "host:1.2.3.4", "type": "host"})
        self.assertTrue(node.get("first_seen"))

    def test_upsert_dedupe_and_merge_props(self):
        g = Graph(target="t")
        g.upsert_node({
            "id": "service:1.2.3.4:443",
            "type": "service",
            "props": {"port": 443, "product": "nginx"},
            "first_seen": "2026-11-16T10:00:00Z",
        })
        g.upsert_node({
            "id": "service:1.2.3.4:443",
            "type": "service",
            "props": {"version": "1.18.0", "product": "nginx-updated"},
            "first_seen": "2026-11-16T08:00:00Z",  # earlier
        })
        # Still a single node (deduped by id)
        self.assertEqual(len(g.nodes_by_type("service")), 1)
        node = g.nodes["service:1.2.3.4:443"]
        # props merged, incoming wins on conflict
        self.assertEqual(node["props"]["port"], 443)
        self.assertEqual(node["props"]["version"], "1.18.0")
        self.assertEqual(node["props"]["product"], "nginx-updated")
        # earliest first_seen kept
        self.assertEqual(node["first_seen"], "2026-11-16T08:00:00Z")


class TestEdges(unittest.TestCase):
    def test_add_edge_dedupe(self):
        g = Graph(target="t")
        g.add_edge("a", "b", "runs-on")
        g.add_edge("a", "b", "runs-on")   # duplicate
        g.add_edge("a", "b", "affects")   # different rel -> distinct
        self.assertEqual(len(g.edges), 2)


class TestMerge(unittest.TestCase):
    def test_merge_upserts_nodes_and_edges(self):
        g = Graph(target="t")
        parsed = {
            "nodes": [
                {"id": "host:1.2.3.4", "type": "host"},
                {"id": "service:1.2.3.4:443", "type": "service"},
            ],
            "edges": [
                {"source": "service:1.2.3.4:443", "target": "host:1.2.3.4", "rel": "runs-on"},
            ],
        }
        g.merge(parsed)
        g.merge(parsed)  # merging again must not duplicate
        self.assertEqual(len(g.nodes), 2)
        self.assertEqual(len(g.edges), 1)


class TestQueries(unittest.TestCase):
    def test_nodes_by_type(self):
        g = Graph(target="t")
        g.upsert_node({"id": "host:1.2.3.4", "type": "host"})
        g.upsert_node({"id": "host:1.2.3.5", "type": "host"})
        g.upsert_node({"id": "service:1.2.3.4:443", "type": "service"})
        self.assertEqual(len(g.nodes_by_type("host")), 2)
        self.assertEqual(len(g.nodes_by_type("service")), 1)

    def test_neighbors(self):
        g = Graph(target="t")
        g.upsert_node({"id": "host:1.2.3.4", "type": "host"})
        g.upsert_node({"id": "service:1.2.3.4:443", "type": "service"})
        g.add_edge("service:1.2.3.4:443", "host:1.2.3.4", "runs-on")
        neigh_ids = {n["id"] for n in g.neighbors("host:1.2.3.4")}
        self.assertEqual(neigh_ids, {"service:1.2.3.4:443"})

    def test_in_scope_filters_out(self):
        g = Graph(target="t")
        g.upsert_node({"id": "host:1.2.3.4", "type": "host", "scope": "in"})
        g.upsert_node({"id": "host:1.2.3.5", "type": "host", "scope": "unknown"})
        g.upsert_node({"id": "host:9.9.9.9", "type": "host", "scope": "out"})
        in_scope_ids = {n["id"] for n in g.in_scope()}
        self.assertIn("host:1.2.3.4", in_scope_ids)
        self.assertIn("host:1.2.3.5", in_scope_ids)      # unknown is kept
        self.assertNotIn("host:9.9.9.9", in_scope_ids)   # out is excluded


class TestSampleRoundTrip(unittest.TestCase):
    def test_sample_loads(self):
        g = Graph.load(SAMPLE_PATH)
        self.assertEqual(g.target, "shop.example.com")
        # Expected finding count (one confirmed critical RCE, one unconfirmed,
        # one theoretical).
        findings = g.nodes_by_type("finding")
        self.assertEqual(len(findings), 3)
        statuses = {f["props"]["status"] for f in findings}
        self.assertIn("confirmed", statuses)
        self.assertIn("theoretical", statuses)
        # The out-of-scope CDN host must be filtered by in_scope().
        in_scope_ids = {n["id"] for n in g.in_scope()}
        self.assertNotIn("host:198.51.100.7", in_scope_ids)

    def test_round_trip_save_load(self):
        g = Graph.load(SAMPLE_PATH)
        node_count = len(g.nodes)
        edge_count = len(g.edges)
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "roundtrip.json")
            g.save(out)
            g2 = Graph.load(out)
            self.assertEqual(len(g2.nodes), node_count)
            self.assertEqual(len(g2.edges), edge_count)
            self.assertEqual(g2.target, g.target)
            # created preserved across save/load
            self.assertEqual(g2.created, g.created)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Offline unit tests for the autonomous orchestration loop.

These tests use SimulatedExecutor exclusively: NO network, NO real tools, and
NO reliance on the live cveintel/codegraph engines (CVE enrichment is disabled
so the loop is fully deterministic). Run from platform/:

    python3 -m unittest orchestrator.test_autoloop
"""

import sys
import unittest
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parent.parent
if str(PLATFORM_ROOT) not in sys.path:
    sys.path.insert(0, str(PLATFORM_ROOT))

from core.graph import Graph
from orchestrator.autoloop import run_loop, SimulatedExecutor


def _seed_single_host_graph():
    """A tiny in-scope host with NO services yet (so plan_next -> nmap)."""
    g = Graph(target="10.0.0.10")
    g.upsert_node({
        "id": "host:10.0.0.10",
        "type": "host",
        "label": "web-01",
        "scope": "in",
        "props": {"ip": "10.0.0.10"},
        "source_tool": "seed",
    })
    return g


def _nmap_service_result():
    """Canned nmap output: discovers one service on the host."""
    return {
        "nodes": [{
            "id": "service:10.0.0.10:22",
            "type": "service",
            "label": "ssh / OpenSSH 8.9p1",
            "scope": "in",
            "props": {"port": 22, "product": "OpenSSH", "version": "8.9p1"},
            "source_tool": "nmap",
        }],
        "edges": [{
            "source": "service:10.0.0.10:22",
            "target": "host:10.0.0.10",
            "rel": "runs-on",
        }],
    }


class TestAutoloopProgression(unittest.TestCase):
    def test_runs_nmap_then_converges(self):
        g = _seed_single_host_graph()
        self.assertEqual(len(g.nodes_by_type("service")), 0)

        executor = SimulatedExecutor({"nmap": _nmap_service_result()})
        summary = run_loop(
            g, registry={}, executor=executor,
            max_rounds=10, authorized=False, enrich_cve=False)

        # nmap must be the very first thing the loop runs (host has no services).
        self.assertTrue(summary["history"], "loop produced no history")
        first = summary["history"][0]
        self.assertEqual(first["round"], 1)
        self.assertEqual(first["tool"], "nmap")
        self.assertGreater(first["added_nodes"], 0)

        # The new service really landed in the graph.
        svcs = g.nodes_by_type("service")
        self.assertEqual(len(svcs), 1)
        self.assertEqual(svcs[0]["id"], "service:10.0.0.10:22")

        # History shows progression: a productive round then convergence.
        self.assertTrue(summary["converged"])
        # It must NOT loop forever: stayed well under the cap.
        self.assertLess(summary["rounds"], 10)

    def test_seen_set_prevents_infinite_loop(self):
        """Even if nmap keeps 'finding' the same service, the seen-set stops it."""
        g = _seed_single_host_graph()
        executor = SimulatedExecutor({"nmap": _nmap_service_result()})
        summary = run_loop(
            g, registry={}, executor=executor,
            max_rounds=5, authorized=False, enrich_cve=False)
        # nmap appears exactly once across the whole run.
        nmap_rounds = [h for h in summary["history"] if h["tool"] == "nmap"]
        self.assertEqual(len(nmap_rounds), 1)
        self.assertLessEqual(summary["rounds"], 5)


class TestAuthorizationGate(unittest.TestCase):
    def _graph_with_http_service(self):
        """A host + HTTP service so plan_next proposes httpx (safe) and nuclei
        (intrusive)."""
        g = Graph(target="10.0.0.10")
        g.upsert_node({
            "id": "host:10.0.0.10", "type": "host", "label": "web-01",
            "scope": "in", "props": {"ip": "10.0.0.10"}, "source_tool": "seed",
        })
        g.upsert_node({
            "id": "service:10.0.0.10:443", "type": "service",
            "label": "https / nginx", "scope": "in",
            "props": {"port": 443, "product": "nginx", "version": "1.18.0",
                      "scheme": "https"},
            "source_tool": "seed",
        })
        g.add_edge("service:10.0.0.10:443", "host:10.0.0.10", "runs-on")
        return g

    def test_intrusive_skipped_when_unauthorized(self):
        g = self._graph_with_http_service()
        # Canned: nuclei (intrusive) would add a finding IF it ran.
        canned = {
            "httpx": {"nodes": [], "edges": []},
            "nuclei": {"nodes": [{
                "id": "finding:x", "type": "finding", "label": "boom",
                "scope": "in", "props": {"status": "unconfirmed"},
                "source_tool": "nuclei",
            }], "edges": []},
        }
        summary = run_loop(
            g, registry={}, executor=SimulatedExecutor(canned),
            max_rounds=8, authorized=False, enrich_cve=False)
        tools_run = {h["tool"] for h in summary["history"]}
        self.assertNotIn("nuclei", tools_run,
                         "intrusive nuclei must not run without --authorized")
        self.assertEqual(len(g.nodes_by_type("finding")), 0)

    def test_intrusive_attempted_when_authorized(self):
        g = self._graph_with_http_service()
        canned = {
            "httpx": {"nodes": [], "edges": []},
            "nuclei": {"nodes": [{
                "id": "finding:x", "type": "finding", "label": "boom",
                "scope": "in", "props": {"status": "unconfirmed"},
                "source_tool": "nuclei",
            }], "edges": []},
        }
        summary = run_loop(
            g, registry={}, executor=SimulatedExecutor(canned),
            max_rounds=8, authorized=True, enrich_cve=False)
        tools_run = {h["tool"] for h in summary["history"]}
        self.assertIn("nuclei", tools_run,
                      "intrusive nuclei must run WITH --authorized")
        self.assertEqual(len(g.nodes_by_type("finding")), 1)


class TestConvergence(unittest.TestCase):
    def test_converges_when_no_actions_possible(self):
        """A graph with only an out-of-scope node yields no runnable actions."""
        g = Graph(target="nothing")
        g.upsert_node({
            "id": "host:1.2.3.4", "type": "host", "label": "oob",
            "scope": "out", "props": {"ip": "1.2.3.4"}, "source_tool": "seed",
        })
        summary = run_loop(
            g, registry={}, executor=SimulatedExecutor({}),
            max_rounds=6, authorized=False, enrich_cve=False)
        self.assertTrue(summary["converged"])
        # Converges immediately: no actions, so round 1 breaks with no history.
        self.assertEqual(summary["history"], [])
        self.assertEqual(summary["rounds"], 1)


if __name__ == "__main__":
    unittest.main()

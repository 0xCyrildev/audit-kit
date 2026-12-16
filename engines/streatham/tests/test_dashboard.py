"""The dashboard is a loopback-only, read-only viewer.

These tests start the real server on an ephemeral port, fetch it over 127.0.0.1 and assert that
it serves the projected graph, refuses writes, and never binds a non-loopback address.
"""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from streatham.dashboard.server import DashboardServer, feed_lines, viewer_graph
from streatham.dryrun import run_scenario
from streatham.graph import build_graph
from streatham.scope import load_guard
from streatham.store import ClaimStore

from tests.helpers import REPO

SCENARIO = REPO / "config" / "scenarios" / "dryrun_web2.json"


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls._tmp.name) / "state"
        run_scenario(SCENARIO, REPO, cls.out)
        scenario = json.loads(SCENARIO.read_text(encoding="utf-8"))
        guard = load_guard(scenario["engagement"], dry_run=True)
        cls.store = ClaimStore(cls.out, scenario["engagement"]["id"], scope=guard, roles=None)
        cls.server = DashboardServer(cls.store, port=0,
                                     feed_path=cls.out / "passes.jsonl")
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = cls.server.url

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)
        cls._tmp.cleanup()

    def _get(self, path, method="GET"):
        request = urllib.request.Request(self.base + path, method=method)
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read(), dict(response.headers)

    def test_binds_loopback_only(self):
        host = self.server.server_address[0]
        self.assertEqual(host, "127.0.0.1")
        self.assertTrue(self.base.startswith("http://127.0.0.1:"))

    def test_index_is_served(self):
        status, body, headers = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"streatham", body.lower())
        self.assertIn(b"startPlainGraph", body)  # works offline when the CDN is unavailable
        self.assertIn("text/html", headers["Content-Type"])
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_graph_api_matches_the_projection(self):
        status, body, _ = self._get("/api/graph")
        self.assertEqual(status, 200)
        data = json.loads(body)
        expected = build_graph(self.store)
        self.assertEqual(len(data["nodes"]), len(expected["nodes"]))
        self.assertEqual(len(data["edges"]), len(expected["edges"]))
        ids = {node["id"] for node in data["nodes"]}
        for edge in data["edges"]:
            self.assertIn(edge["source"], ids)
            self.assertIn(edge["target"], ids)
        for node in data["nodes"]:
            for key in ("id", "type", "label", "scope", "props", "source_tool"):
                self.assertIn(key, node)

    def test_feed_api(self):
        status, body, _ = self._get("/api/feed")
        self.assertEqual(status, 200)
        lines = json.loads(body)["lines"]
        self.assertTrue(lines)
        self.assertTrue(all(isinstance(line, str) for line in lines))

    def test_unknown_path_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self._get("/etc/passwd")
        self.assertEqual(caught.exception.code, 404)
        caught.exception.close()

    def test_writes_are_refused(self):
        request = urllib.request.Request(self.base + "/api/graph", data=b"{}", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 405)
        caught.exception.close()

    def test_head_has_no_body(self):
        request = urllib.request.Request(self.base + "/api/graph", method="HEAD")
        with urllib.request.urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(), b"")
            self.assertGreater(int(response.headers["Content-Length"]), 0)


class ViewerTests(unittest.TestCase):
    def test_viewer_graph_maps_claim_fields(self):
        node = {"id": "C-0001", "kind": "claim", "status": "poc-confirmed", "claim_type": "vulnerability",
                "severity": "high", "attack_class": "authz_idor", "produced_by": "web2.authz",
                "component": "api:/orders/{id}", "asset": "app", "hypothesis": "h",
                "checklist_items": ["BE-077"], "vectors": [38]}
        graph = {"engagement_id": "e", "nodes": [node], "edges": []}
        out = viewer_graph(graph)
        mapped = out["nodes"][0]
        self.assertEqual(mapped["type"], "finding")
        self.assertEqual(mapped["props"]["status"], "poc-confirmed")
        self.assertEqual(mapped["props"]["severity"], "high")

    def test_feed_lines_formats_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "passes.jsonl"
            path.write_text('{"event": "brief", "role": "web2.authz", "pass": 1, "at": "2026-01-01T00:00:00Z"}\n'
                            'not json\n', encoding="utf-8")
            lines = feed_lines(path)
            self.assertEqual(len(lines), 2)
            self.assertIn("role=web2.authz", lines[0])
            self.assertEqual(lines[1], "not json")


if __name__ == "__main__":
    unittest.main()

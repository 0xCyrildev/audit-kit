#!/usr/bin/env python3
"""Unit tests for the newly added tool-output parsers.

Writes a tiny inline fixture for each parser to a temp file and asserts the
returned nodes/edges carry the ids/types/props required by CONTRACT.md Section
1, and that core.graph.Graph.merge() accepts them.

Run from agentic-platform/ with:
    python3 -m unittest tools.parsers.test_new_parsers
"""
import json
import os
import tempfile
import unittest

try:
    from tools.parsers import (subfinder, masscan, whatweb, gobuster, katana,
                               trufflehog)
    from core.graph import Graph
except ImportError:  # pragma: no cover - fallback for direct invocation
    import sys
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.dirname(os.path.dirname(here)))  # platform/
    from tools.parsers import (subfinder, masscan, whatweb, gobuster, katana,
                               trufflehog)
    from core.graph import Graph


# --------------------------------------------------------------------------
# Inline fixtures
# --------------------------------------------------------------------------
SUBFINDER_JSONL = "\n".join([
    json.dumps({"host": "api.example.com", "source": "crtsh"}),
    json.dumps({"host": "mail.example.com", "source": "dnsdumpster",
                "ip": "10.0.0.9"}),
])

MASSCAN_JSON = json.dumps([
    {"ip": "10.0.0.5", "ports": [{"port": 443, "proto": "tcp", "status": "open"},
                                 {"port": 22, "proto": "tcp", "status": "open"}]},
    {"ip": "10.0.0.6", "ports": [{"port": 80, "proto": "tcp", "status": "open"}]},
])

WHATWEB_JSON = json.dumps([
    {"target": "https://web.example.com", "http_status": 200,
     "plugins": {"nginx": {}, "JQuery": {}, "Country": {}}},
    {"target": "https://web.example.com/admin", "http_status": 403,
     "plugins": {"nginx": {}}},
])

GOBUSTER_TXT = """===============================================================
Gobuster v3.6
[+] Url:                     http://web.example.com
[+] Method:                  GET
===============================================================
/admin                (Status: 200) [Size: 1234]
/backup               (Status: 301) [Size: 0]
/.htaccess            (Status: 403) [Size: 277]
garbage banner line without a status
===============================================================
Finished
===============================================================
"""

KATANA_JSONL = "\n".join([
    json.dumps({"endpoint": "https://web.example.com/login", "method": "GET"}),
    json.dumps({"url": "https://web.example.com/search?q=1"}),
    json.dumps({"request": {"endpoint": "https://web.example.com/api/v1",
                            "method": "POST"}}),
])

# A realistic trufflehog finding — note Raw holds the actual secret value, which
# must NOT leak into any node.
RAW_SECRET = "AKIA" "IOSFODNN7EXAMPLESECRETVALUE12345"
TRUFFLEHOG_JSONL = "\n".join([
    json.dumps({
        "DetectorName": "AWS",
        "Raw": RAW_SECRET,
        "Verified": True,
        "SourceMetadata": {"Data": {"Git": {
            "repository": "https://github.com/acme/app",
            "file": "config/prod.py", "line": 42}}},
    }),
    json.dumps({
        "DetectorName": "GenericApiKey",
        "Raw": "sk_live_SUPERSECRETTOKEN",
        "Verified": False,
        "SourceMetadata": {"Data": {"Filesystem": {"file": "/srv/app/.env"}}},
    }),
])


class _Base(unittest.TestCase):
    def _write(self, content, suffix):
        fd, path = tempfile.mkstemp(suffix=suffix)
        with os.fdopen(fd, "w") as fh:
            fh.write(content)
        self.addCleanup(os.remove, path)
        return path

    def _assert_shape(self, result):
        self.assertIn("nodes", result)
        self.assertIn("edges", result)
        self.assertIsInstance(result["nodes"], list)
        self.assertIsInstance(result["edges"], list)
        for node in result["nodes"]:
            for key in ("id", "type", "label", "scope", "props", "source_tool"):
                self.assertIn(key, node, "node missing %r: %r" % (key, node))
            self.assertIn(":", node["id"])
        for edge in result["edges"]:
            for key in ("source", "target", "rel"):
                self.assertIn(key, edge)

    def _merge_ok(self, result):
        """Graph.merge() must accept the parsed nodes/edges without error."""
        g = Graph(target="example.com")
        g.merge(result)
        return g


class TestSubfinder(_Base):
    def test_parse(self):
        result = subfinder.parse(self._write(SUBFINDER_JSONL, ".jsonl"))
        self._assert_shape(result)
        ids = {n["id"]: n for n in result["nodes"]}
        self.assertIn("subdomain:api.example.com", ids)
        self.assertIn("subdomain:mail.example.com", ids)
        self.assertEqual(ids["subdomain:api.example.com"]["type"], "subdomain")
        self.assertEqual(ids["subdomain:api.example.com"]["source_tool"], "subfinder")
        # Resolved record also produced a host node + runs-on edge.
        self.assertIn("host:10.0.0.9", ids)
        self.assertEqual(ids["host:10.0.0.9"]["type"], "host")
        self.assertIn({"source": "subdomain:mail.example.com",
                       "target": "host:10.0.0.9", "rel": "runs-on"},
                      result["edges"])
        self._merge_ok(result)


class TestMasscan(_Base):
    def test_parse(self):
        result = masscan.parse(self._write(MASSCAN_JSON, ".json"))
        self._assert_shape(result)
        ids = {n["id"]: n for n in result["nodes"]}
        self.assertIn("host:10.0.0.5", ids)
        self.assertIn("service:10.0.0.5:443", ids)
        self.assertIn("service:10.0.0.5:22", ids)
        self.assertIn("service:10.0.0.6:80", ids)
        svc = ids["service:10.0.0.5:443"]
        self.assertEqual(svc["type"], "service")
        self.assertEqual(svc["props"]["port"], 443)
        self.assertEqual(svc["props"]["proto"], "tcp")
        self.assertEqual(svc["source_tool"], "masscan")
        self.assertIn({"source": "service:10.0.0.5:443",
                       "target": "host:10.0.0.5", "rel": "runs-on"},
                      result["edges"])
        self._merge_ok(result)


class TestWhatweb(_Base):
    def test_parse(self):
        result = whatweb.parse(self._write(WHATWEB_JSON, ".json"))
        self._assert_shape(result)
        ids = {n["id"]: n for n in result["nodes"]}
        self.assertIn("endpoint:https://web.example.com", ids)
        ep = ids["endpoint:https://web.example.com"]
        self.assertEqual(ep["type"], "endpoint")
        self.assertEqual(ep["props"]["status"], 200)
        self.assertIn("nginx", ep["props"]["tech"])
        self.assertIn("JQuery", ep["props"]["tech"])
        self.assertEqual(ep["source_tool"], "whatweb")
        self._merge_ok(result)


class TestGobuster(_Base):
    def test_parse(self):
        result = gobuster.parse(self._write(GOBUSTER_TXT, ".txt"))
        self._assert_shape(result)
        ids = {n["id"]: n for n in result["nodes"]}
        # Base URL from the banner is joined onto the paths.
        self.assertIn("endpoint:http://web.example.com/admin", ids)
        self.assertIn("endpoint:http://web.example.com/backup", ids)
        self.assertIn("endpoint:http://web.example.com/.htaccess", ids)
        ep = ids["endpoint:http://web.example.com/admin"]
        self.assertEqual(ep["type"], "endpoint")
        self.assertEqual(ep["props"]["status"], 200)
        self.assertEqual(ep["props"]["size"], 1234)
        self.assertEqual(ep["props"]["path"], "/admin")
        self.assertEqual(ep["source_tool"], "gobuster")
        # Banner / garbage lines produced no nodes.
        self.assertEqual(len(result["nodes"]), 3)
        self._merge_ok(result)

    def test_no_base_url(self):
        txt = "/admin (Status: 200) [Size: 10]\n/login (Status: 302)\n"
        result = gobuster.parse(self._write(txt, ".txt"))
        ids = {n["id"]: n for n in result["nodes"]}
        self.assertIn("endpoint:/admin", ids)
        self.assertIn("endpoint:/login", ids)
        self.assertIsNone(ids["endpoint:/login"]["props"]["size"])
        self._merge_ok(result)


class TestKatana(_Base):
    def test_parse(self):
        result = katana.parse(self._write(KATANA_JSONL, ".jsonl"))
        self._assert_shape(result)
        ids = {n["id"]: n for n in result["nodes"]}
        self.assertIn("endpoint:https://web.example.com/login", ids)
        self.assertIn("endpoint:https://web.example.com/search?q=1", ids)
        self.assertIn("endpoint:https://web.example.com/api/v1", ids)
        ep = ids["endpoint:https://web.example.com/login"]
        self.assertEqual(ep["type"], "endpoint")
        self.assertEqual(ep["props"]["method"], "GET")
        self.assertEqual(ep["source_tool"], "katana")
        self._merge_ok(result)


class TestTrufflehog(_Base):
    def test_parse(self):
        result = trufflehog.parse(self._write(TRUFFLEHOG_JSONL, ".jsonl"))
        self._assert_shape(result)
        ids = {n["id"]: n for n in result["nodes"]}
        self.assertIn("finding:secret:AWS:1", ids)
        self.assertIn("finding:secret:GenericApiKey:2", ids)
        f = ids["finding:secret:AWS:1"]
        self.assertEqual(f["type"], "finding")
        self.assertEqual(f["props"]["severity"], "high")
        self.assertEqual(f["props"]["status"], "unconfirmed")
        self.assertEqual(f["props"]["cwe"], "CWE-798")
        self.assertIn("REDACTED", f["props"]["evidence"])
        self.assertEqual(f["source_tool"], "trufflehog")
        # affects edge to the repo endpoint.
        self.assertIn({"source": "finding:secret:AWS:1",
                       "target": "endpoint:https://github.com/acme/app",
                       "rel": "affects"},
                      result["edges"])
        # Second finding links to the file path.
        self.assertIn({"source": "finding:secret:GenericApiKey:2",
                       "target": "endpoint:/srv/app/.env", "rel": "affects"},
                      result["edges"])
        self._merge_ok(result)

    def test_raw_secret_never_stored(self):
        """The raw secret value must appear in NO node (only a redacted locator)."""
        result = trufflehog.parse(self._write(TRUFFLEHOG_JSONL, ".jsonl"))
        blob = json.dumps(result)
        self.assertNotIn(RAW_SECRET, blob)
        self.assertNotIn("sk_live_SUPERSECRETTOKEN", blob)
        for node in result["nodes"]:
            for v in node["props"].values():
                self.assertNotIn(RAW_SECRET, str(v))


if __name__ == "__main__":
    unittest.main()

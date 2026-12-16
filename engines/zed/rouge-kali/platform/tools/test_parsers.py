#!/usr/bin/env python3
"""Unit tests for the tool-output parsers.

Writes tiny fixture outputs to temp files and asserts each parse() returns
nodes/edges with the ids/types/shape required by CONTRACT.md Section 1.

Run from agentic-platform/ with:  python3 -m unittest tools.test_parsers
"""
import json
import os
import tempfile
import unittest

# Support both "python3 -m unittest tools.test_parsers" (package import) and
# direct execution from within the tools/ directory.
try:
    from tools.parsers import nmap, httpx, nuclei, ffuf
except ImportError:  # pragma: no cover - fallback for direct invocation
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from parsers import nmap, httpx, nuclei, ffuf


NMAP_XML = """<?xml version="1.0"?>
<nmaprun scanner="nmap">
  <host>
    <address addr="10.0.0.5" addrtype="ipv4"/>
    <hostnames><hostname name="web.example.com" type="PTR"/></hostnames>
    <ports>
      <port protocol="tcp" portid="443">
        <state state="open"/>
        <service name="https" product="nginx" version="1.18.0"/>
      </port>
      <port protocol="tcp" portid="22">
        <state state="open"/>
        <service name="ssh" product="OpenSSH" version="8.2"/>
      </port>
      <port protocol="tcp" portid="8080">
        <state state="closed"/>
        <service name="http-proxy"/>
      </port>
    </ports>
  </host>
</nmaprun>
"""

HTTPX_JSONL = "\n".join([
    json.dumps({"url": "https://web.example.com", "status_code": 200,
                "webserver": "nginx", "tech": ["nginx", "PHP"], "title": "Home"}),
    json.dumps({"url": "https://web.example.com/admin", "status_code": 403,
                "webserver": "nginx", "tech": ["nginx"]}),
])

NUCLEI_JSONL = "\n".join([
    json.dumps({
        "template-id": "CVE-2021-1234",
        "host": "https://web.example.com",
        "matched-at": "https://web.example.com/vuln",
        "info": {"name": "Example RCE", "severity": "high",
                 "classification": {"cwe-id": ["CWE-78"]}},
    }),
    json.dumps({
        "template-id": "weak-tls",
        "host": "10.0.0.5",
        "matched-at": "10.0.0.5:443",
        "info": {"name": "Weak TLS", "severity": "unknown"},
    }),
])

FFUF_JSON = json.dumps({
    "results": [
        {"url": "https://web.example.com/admin", "status": 200,
         "length": 1234, "words": 56},
        {"url": "https://web.example.com/backup", "status": 301,
         "length": 0, "words": 1},
    ]
})


class ParserTestBase(unittest.TestCase):
    def _write(self, content, suffix):
        fd, path = tempfile.mkstemp(suffix=suffix)
        with os.fdopen(fd, "w") as fh:
            fh.write(content)
        self.addCleanup(os.remove, path)
        return path

    def _assert_graph_shape(self, result):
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


class TestNmapParser(ParserTestBase):
    def test_parse(self):
        path = self._write(NMAP_XML, ".xml")
        result = nmap.parse(path)
        self._assert_graph_shape(result)

        ids = {n["id"]: n for n in result["nodes"]}
        self.assertIn("host:10.0.0.5", ids)
        self.assertEqual(ids["host:10.0.0.5"]["type"], "host")
        # Only the two open ports become services; closed 8080 is skipped.
        self.assertIn("service:10.0.0.5:443", ids)
        self.assertIn("service:10.0.0.5:22", ids)
        self.assertNotIn("service:10.0.0.5:8080", ids)

        svc = ids["service:10.0.0.5:443"]
        self.assertEqual(svc["type"], "service")
        self.assertEqual(svc["props"]["port"], 443)
        self.assertEqual(svc["props"]["service"], "https")
        self.assertEqual(svc["props"]["product"], "nginx")
        self.assertEqual(svc["props"]["version"], "1.18.0")
        self.assertEqual(svc["source_tool"], "nmap")

        # service -> host runs-on edge exists.
        self.assertIn(
            {"source": "service:10.0.0.5:443", "target": "host:10.0.0.5",
             "rel": "runs-on"},
            result["edges"])


class TestHttpxParser(ParserTestBase):
    def test_parse(self):
        path = self._write(HTTPX_JSONL, ".jsonl")
        result = httpx.parse(path)
        self._assert_graph_shape(result)

        ids = {n["id"]: n for n in result["nodes"]}
        self.assertIn("endpoint:https://web.example.com", ids)
        self.assertIn("endpoint:https://web.example.com/admin", ids)

        ep = ids["endpoint:https://web.example.com"]
        self.assertEqual(ep["type"], "endpoint")
        self.assertEqual(ep["props"]["status"], 200)
        self.assertEqual(ep["props"]["webserver"], "nginx")
        self.assertEqual(ep["props"]["tech"], ["nginx", "PHP"])
        self.assertEqual(ep["source_tool"], "httpx")


class TestNucleiParser(ParserTestBase):
    def test_parse(self):
        path = self._write(NUCLEI_JSONL, ".jsonl")
        result = nuclei.parse(path)
        self._assert_graph_shape(result)

        ids = {n["id"]: n for n in result["nodes"]}
        fid = "finding:CVE-2021-1234:https://web.example.com"
        self.assertIn(fid, ids)
        finding = ids[fid]
        self.assertEqual(finding["type"], "finding")
        self.assertEqual(finding["props"]["severity"], "high")
        self.assertEqual(finding["props"]["status"], "unconfirmed")
        self.assertEqual(finding["props"]["cwe"], "CWE-78")
        self.assertEqual(finding["props"]["evidence"],
                         "https://web.example.com/vuln")
        self.assertEqual(finding["source_tool"], "nuclei")

        # Unknown severity is normalized to info.
        fid2 = "finding:weak-tls:10.0.0.5"
        self.assertEqual(ids[fid2]["props"]["severity"], "info")

        # affects edge to the endpoint (url-shaped host).
        self.assertIn(
            {"source": fid, "target": "endpoint:https://web.example.com",
             "rel": "affects"},
            result["edges"])
        # affects edge to a bare host when host is not a url.
        self.assertIn(
            {"source": fid2, "target": "host:10.0.0.5", "rel": "affects"},
            result["edges"])


class TestFfufParser(ParserTestBase):
    def test_parse(self):
        path = self._write(FFUF_JSON, ".json")
        result = ffuf.parse(path)
        self._assert_graph_shape(result)

        ids = {n["id"]: n for n in result["nodes"]}
        self.assertIn("endpoint:https://web.example.com/admin", ids)
        self.assertIn("endpoint:https://web.example.com/backup", ids)

        ep = ids["endpoint:https://web.example.com/admin"]
        self.assertEqual(ep["type"], "endpoint")
        self.assertEqual(ep["props"]["status"], 200)
        self.assertEqual(ep["source_tool"], "ffuf")


class TestRegistryValid(unittest.TestCase):
    def test_registry_parses(self):
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "registry.json")) as fh:
            data = json.load(fh)
        self.assertIn("tools", data)
        self.assertGreaterEqual(len(data["tools"]), 40)
        valid_cats = {"recon", "web", "vuln", "exploit", "password", "post"}
        for tool in data["tools"]:
            for key in ("name", "category", "binary", "invocation",
                        "output_format", "parser", "produces", "consumes",
                        "safe"):
                self.assertIn(key, tool, "%r missing %r" % (tool.get("name"), key))
            self.assertIn(tool["category"], valid_cats)
            self.assertIsInstance(tool["safe"], bool)
            self.assertIsInstance(tool["produces"], list)
            self.assertIsInstance(tool["consumes"], list)


if __name__ == "__main__":
    unittest.main()

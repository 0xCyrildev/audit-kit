"""Unit tests for the codegraph layer.

Run from the platform/ directory:

    python3 -m unittest codegraph.test_codegraph
"""

import os
import sys
import tempfile
import unittest

from streatham.codegraph import python_analyzer, rust_ingest


# A web-handler-looking function whose PARAMETER flows into os.system(...),
# plus a helper it calls (to exercise the call graph).
_SAMPLE_PY = '''
import os

def build_cmd(name):
    return "ping " + name

@app.route("/run")
def handle_run(cmd):
    helper(cmd)
    os.system("echo " + cmd)   # untrusted param -> command injection sink
    return "ok"

def helper(x):
    return x.upper()
'''


def _nodes_by_type(result, t):
    return [n for n in result["nodes"] if n.get("type") == t]


def _edges_by_rel(result, rel):
    return [e for e in result["edges"] if e.get("rel") == rel]


class PythonAnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="codegraph_test_")
        self.pyfile = os.path.join(self.tmp, "app.py")
        with open(self.pyfile, "w", encoding="utf-8") as fh:
            fh.write(_SAMPLE_PY)
        self.result = python_analyzer.analyze_path(self.tmp)

    def test_source_function_node_for_handler(self):
        fns = _nodes_by_type(self.result, "source_function")
        names = {n["label"] for n in fns}
        self.assertIn("handle_run", names)
        self.assertIn("helper", names)
        handler = next(n for n in fns if n["label"] == "handle_run")
        self.assertTrue(handler["props"]["is_entry"])
        self.assertIn("cmd", handler["props"]["args"])
        self.assertEqual(handler["source_tool"], "codegraph")

    def test_calls_edge(self):
        calls = _edges_by_rel(self.result, "calls")
        # handle_run -> helper must exist.
        handler = next(n for n in _nodes_by_type(self.result, "source_function")
                       if n["label"] == "handle_run")
        helper = next(n for n in _nodes_by_type(self.result, "source_function")
                      if n["label"] == "helper")
        pairs = {(e["source"], e["target"]) for e in calls}
        self.assertIn((handler["id"], helper["id"]), pairs)

    def test_sink_node_command_injection(self):
        sinks = _nodes_by_type(self.result, "sink")
        self.assertTrue(sinks, "expected at least one sink node")
        sink = sinks[0]
        self.assertEqual(sink["props"]["vuln_class"], "command-injection")
        self.assertEqual(sink["props"]["cwe"], "CWE-78")
        self.assertEqual(sink["source_tool"], "codegraph")
        # the enclosing function reaches it
        reaches = _edges_by_rel(self.result, "reaches")
        self.assertTrue(any(e["target"] == sink["id"] for e in reaches))

    def test_finding_unconfirmed_reaches_sink(self):
        findings = _nodes_by_type(self.result, "finding")
        self.assertTrue(findings, "expected a taint finding")
        f = findings[0]
        self.assertEqual(f["props"]["status"], "unconfirmed")
        self.assertEqual(f["props"]["severity"], "high")
        self.assertEqual(f["props"]["cwe"], "CWE-78")
        self.assertEqual(f["props"]["vuln_class"], "command-injection")
        # finding -> sink via "affects"
        sinks = {n["id"] for n in _nodes_by_type(self.result, "sink")}
        affects = _edges_by_rel(self.result, "affects")
        self.assertTrue(any(e["source"] == f["id"] and e["target"] in sinks
                            for e in affects))

    def test_no_false_finding_without_taint(self):
        # A sink whose argument is a constant (no param flow) must NOT be flagged.
        src = "import os\n\ndef main():\n    os.system('ls -la')\n"
        d = tempfile.mkdtemp(prefix="codegraph_notaint_")
        with open(os.path.join(d, "x.py"), "w", encoding="utf-8") as fh:
            fh.write(src)
        res = python_analyzer.analyze_path(d)
        self.assertTrue(_nodes_by_type(res, "sink"))          # sink still detected
        self.assertFalse(_nodes_by_type(res, "finding"))      # but no taint finding


# A tiny inline audit-scan JSON (matches the auditor-tools README schema).
_SAMPLE_SCAN = {
    "root": "programs/demo/src",
    "files_scanned": 1,
    "instructions": [
        {"name": "process_deposit", "file": "lib.rs", "line": 10,
         "args": [{"name": "amount", "ty": "u64"}]},
    ],
    "functions": [
        {"name": "helper_add", "file": "lib.rs", "line": 40, "pub": False},
    ],
    "arithmetic_sites": [
        {"file": "lib.rs", "line": 12, "op": "+", "snippet": "balance + amount"},
    ],
    "panic_sites": [
        {"file": "lib.rs", "line": 15, "kind": "unwrap", "snippet": "x.unwrap()"},
    ],
    "unsafe_blocks": [
        {"file": "lib.rs", "line": 44},
    ],
    "cpi_sites": [
        {"file": "lib.rs", "line": 20, "kind": "invoke", "snippet": "invoke(&ix, &accts)"},
    ],
}


class RustIngestTests(unittest.TestCase):
    def setUp(self):
        self.result = rust_ingest.ingest_scan_obj(_SAMPLE_SCAN)

    def test_source_function_nodes(self):
        fns = _nodes_by_type(self.result, "source_function")
        names = {n["label"] for n in fns}
        self.assertIn("process_deposit", names)
        self.assertIn("helper_add", names)
        instr = next(n for n in fns if n["label"] == "process_deposit")
        self.assertTrue(instr["props"]["is_entry"])
        self.assertEqual(instr["source_tool"], "codegraph")

    def test_sink_nodes_and_reaches(self):
        sinks = _nodes_by_type(self.result, "sink")
        vuln_classes = {n["props"]["vuln_class"] for n in sinks}
        # one sink per site array
        self.assertIn("integer-overflow", vuln_classes)
        self.assertIn("denial-of-service", vuln_classes)
        self.assertIn("memory-safety", vuln_classes)
        self.assertIn("unverified-cpi", vuln_classes)
        # arithmetic site at line 12 should be attributed to process_deposit (line 10)
        reaches = _edges_by_rel(self.result, "reaches")
        self.assertTrue(reaches)

    def test_ingest_from_file(self):
        import json
        d = tempfile.mkdtemp(prefix="codegraph_scan_")
        p = os.path.join(d, "surface.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(_SAMPLE_SCAN, fh)
        res = rust_ingest.ingest_scan_json(p)
        self.assertTrue(_nodes_by_type(res, "source_function"))
        self.assertTrue(_nodes_by_type(res, "sink"))


class SchemaConformanceTests(unittest.TestCase):
    """The emitted document must be well-formed: unique node ids, known endpoints."""

    def _check(self, result):
        ids = [n["id"] for n in result["nodes"]]
        self.assertEqual(len(ids), len(set(ids)))
        known = set(ids)
        for node in result["nodes"]:
            self.assertIn(node["type"], {"source_function", "sink", "finding"})
            self.assertIn("props", node)
        for edge in result["edges"]:
            self.assertIn(edge["source"], known)
            self.assertIn(edge["target"], known)
            self.assertIn(edge["rel"], {"calls", "reaches", "affects"})
        return known

    def test_python_result_is_well_formed(self):
        d = tempfile.mkdtemp(prefix="codegraph_merge_")
        with open(os.path.join(d, "app.py"), "w", encoding="utf-8") as fh:
            fh.write(_SAMPLE_PY)
        result = python_analyzer.analyze_path(d)
        known = self._check(result)
        self.assertTrue(_nodes_by_type(result, "source_function"))
        self.assertTrue(_nodes_by_type(result, "sink"))
        self.assertTrue(_nodes_by_type(result, "finding"))

    def test_rust_result_is_well_formed(self):
        self._check(rust_ingest.ingest_scan_obj(_SAMPLE_SCAN))

if __name__ == "__main__":
    unittest.main()

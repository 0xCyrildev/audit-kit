"""Cross-module (cross-file) taint tests for the codegraph Python analyzer.

Run from the platform/ directory:

    python3 -m unittest codegraph.test_crossmodule codegraph.test_codegraph
"""

import os
import sys
import tempfile
import unittest

_PLATFORM_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PLATFORM_DIR not in sys.path:
    sys.path.insert(0, _PLATFORM_DIR)

from core.graph import Graph  # noqa: E402

from codegraph import python_analyzer  # noqa: E402


_A_PY = '''
from b import run_ping

@app.route("/ping")
def handle_ping(host):
    return run_ping(host)
'''

_B_TAINTED = '''
import os

def run_ping(target):
    cmd = "ping -c 1 " + target
    return os.system(cmd)
'''

_B_CONSTANT = '''
import os

def run_ping(target):
    return os.system("ping -c 1 127.0.0.1")
'''


def _write_tree(files):
    root = tempfile.mkdtemp(prefix="codegraph_xmod_")
    for rel, text in files.items():
        full = os.path.join(root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(text)
    return root


def _analyze(files):
    return python_analyzer.analyze_path(_write_tree(files))


def _by_type(result, t):
    return [n for n in result["nodes"] if n.get("type") == t]


def _fn(result, label, filename=None):
    for n in _by_type(result, "source_function"):
        if n["label"] == label and (filename is None or n["props"]["file"] == filename):
            return n
    raise AssertionError("no source_function {!r} in {!r}".format(label, filename))


def _pairs(result, rel):
    return {(e["source"], e["target"]) for e in result["edges"] if e["rel"] == rel}


class CrossModuleTaintTests(unittest.TestCase):
    def setUp(self):
        self.result = _analyze({"a.py": _A_PY, "b.py": _B_TAINTED})

    def test_source_functions_in_both_files(self):
        handler = _fn(self.result, "handle_ping", "a.py")
        helper = _fn(self.result, "run_ping", "b.py")
        self.assertTrue(handler["props"]["is_entry"])
        self.assertEqual(handler["props"]["args"], ["host"])
        self.assertEqual(helper["source_tool"], "codegraph")

    def test_cross_file_calls_edge(self):
        handler = _fn(self.result, "handle_ping", "a.py")
        helper = _fn(self.result, "run_ping", "b.py")
        self.assertIn((handler["id"], helper["id"]), _pairs(self.result, "calls"))

    def test_sink_in_b(self):
        sinks = _by_type(self.result, "sink")
        self.assertEqual(len(sinks), 1)
        sink = sinks[0]
        self.assertEqual(sink["props"]["file"], "b.py")
        self.assertEqual(sink["props"]["cwe"], "CWE-78")
        self.assertEqual(sink["props"]["vuln_class"], "command-injection")
        helper = _fn(self.result, "run_ping", "b.py")
        self.assertIn((helper["id"], sink["id"]), _pairs(self.result, "reaches"))

    def test_exactly_one_finding_naming_entry_and_sink(self):
        findings = _by_type(self.result, "finding")
        self.assertEqual(len(findings), 1)
        f = findings[0]
        props = f["props"]
        self.assertEqual(props["status"], "unconfirmed")
        self.assertEqual(props["severity"], "high")
        self.assertEqual(props["cwe"], "CWE-78")
        self.assertEqual(props["vuln_class"], "command-injection")
        self.assertEqual(f["source_tool"], "codegraph")
        # evidence makes the cross-file path visible: entry in a.py, sink in b.py
        sink = _by_type(self.result, "sink")[0]
        self.assertIn("a.py:handle_ping", props["evidence"])
        self.assertIn("b.py:{}".format(sink["props"]["line"]), props["evidence"])
        self.assertEqual(props["entry"], _fn(self.result, "handle_ping", "a.py")["id"])
        self.assertTrue(props["cross_file"])
        self.assertIn((f["id"], sink["id"]), _pairs(self.result, "affects"))

    def test_result_merges_into_graph(self):
        g = Graph(target="codegraph-xmod")
        g.merge(self.result)   # must not raise
        self.assertEqual(len(g.nodes_by_type("finding")), 1)

    def test_constant_sink_in_helper_is_not_flagged(self):
        res = _analyze({"a.py": _A_PY, "b.py": _B_CONSTANT})
        self.assertTrue(_by_type(res, "sink"))            # sink still detected
        self.assertFalse(_by_type(res, "finding"))        # but nothing tainted
        # the cross-file call is still in the call graph
        self.assertIn((_fn(res, "handle_ping")["id"], _fn(res, "run_ping")["id"]),
                      _pairs(res, "calls"))


class CallResolutionTests(unittest.TestCase):
    def test_import_module_attribute_call(self):
        res = _analyze({
            "a.py": "import b\n\ndef handle(x):\n    return b.run_ping(x)\n",
            "b.py": _B_TAINTED,
        })
        self.assertIn((_fn(res, "handle")["id"], _fn(res, "run_ping")["id"]),
                      _pairs(res, "calls"))
        f = _by_type(res, "finding")
        self.assertEqual(len(f), 1)
        self.assertIn("a.py:handle", f[0]["props"]["evidence"])

    def test_alias_package_and_relative_imports(self):
        res = _analyze({
            "pkg/__init__.py": "",
            "pkg/web.py": ("from .util import shell as sh\n"
                           "import pkg.util as u\n\n"
                           "def handle_a(q):\n    return sh(q)\n\n"
                           "def handle_b(q):\n    return u.shell(q)\n"),
            "pkg/util.py": "import os\n\ndef shell(c):\n    return os.popen(c)\n",
        })
        calls = _pairs(res, "calls")
        shell = _fn(res, "shell")["id"]
        self.assertIn((_fn(res, "handle_a")["id"], shell), calls)
        self.assertIn((_fn(res, "handle_b")["id"], shell), calls)
        self.assertEqual(len(_by_type(res, "finding")), 1)

    def test_three_files_deep(self):
        res = _analyze({
            "a.py": ("from b import mid\n\n@app.post('/x')\n"
                     "def view_x(payload):\n    return mid(1, payload)\n"),
            "b.py": "import c\n\ndef mid(n, data):\n    blob = data\n    return c.sink(blob)\n",
            "c.py": "import pickle\n\ndef sink(raw):\n    return pickle.loads(raw)\n",
        })
        findings = _by_type(res, "finding")
        self.assertEqual(len(findings), 1)
        props = findings[0]["props"]
        self.assertEqual(props["cwe"], "CWE-502")
        self.assertEqual([p.split(":")[1] for p in props["path"]], ["a.py", "b.py", "c.py"])
        self.assertIn("a.py:view_x", props["evidence"])
        self.assertIn("c.py:4", props["evidence"])

    def test_unimported_same_name_is_not_linked_across_files(self):
        # a.py calls obj.run(...) but never imports b: no cross-file guess.
        res = _analyze({
            "a.py": "def handle(obj, x):\n    return obj.run(x)\n",
            "b.py": "import os\n\ndef run(c):\n    return os.system(c)\n",
        })
        self.assertNotIn((_fn(res, "handle")["id"], _fn(res, "run")["id"]),
                         _pairs(res, "calls"))

    def test_untainted_argument_does_not_name_the_caller(self):
        # handler passes a CONSTANT to the helper: the helper's own parameter
        # still reaches the sink (it is a module-level entry itself), but the
        # trace must not blame handle()'s parameter for it.
        res = _analyze({
            "a.py": "from b import run_ping\n\ndef handle(host):\n    return run_ping('localhost')\n",
            "b.py": _B_TAINTED,
        })
        f = _by_type(res, "finding")
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0]["props"]["entry"], _fn(res, "run_ping")["id"])
        self.assertFalse(f[0]["props"]["cross_file"])

    def test_call_cycle_terminates(self):
        res = _analyze({
            "a.py": "from b import pong\n\ndef ping(x):\n    return pong(x)\n",
            "b.py": ("import os\nfrom a import ping\n\n"
                     "def pong(y):\n    os.system(y)\n    return ping(y)\n"),
        })
        calls = _pairs(res, "calls")
        self.assertIn((_fn(res, "ping")["id"], _fn(res, "pong")["id"]), calls)
        self.assertIn((_fn(res, "pong")["id"], _fn(res, "ping")["id"]), calls)
        self.assertEqual(len(_by_type(res, "finding")), 1)


if __name__ == "__main__":
    unittest.main()

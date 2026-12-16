"""Static code graph analysis: call graphs, RCE-class sinks and taint paths.

Two analysers, both pure and offline:

* ``python_analyzer.analyze_path(root)`` parses Python source with ``ast``, builds the call
  graph across modules, detects dangerous sinks and traces tainted entry-point parameters to
  them, emitting ``source_function`` / ``sink`` / ``finding`` nodes with ``calls`` /
  ``reaches`` / ``affects`` edges.
* ``rust_ingest.ingest_scan_json(path)`` ingests the JSON surface produced by an external Rust
  audit scan, mapping sink categories (panic, CPI, unsafe, ...) to CWE and vuln classes.

Ported from the vendored Rogue Kali corpus; see ``knowledge/ATTRIBUTION.md``. The analyzers
read source files and emit data: they execute no target code and make no network calls. Their
output is reconnaissance for a brief, not a finding - a sink is a place to look, and a taint path
still needs a claim, a challenge and a triager rerun before it means anything.
"""

from __future__ import annotations

from . import python_analyzer, rust_ingest, schema_ext

SOURCE_TOOL = "codegraph"


def analyze(src: str | None = None, rust_scan: str | None = None) -> dict:
    """Merge analyser output into one ``{nodes, edges}`` document."""
    nodes, edges = [], []

    def merge(result):
        known = {node["id"] for node in nodes}
        for node in result.get("nodes") or []:
            if node["id"] not in known:
                known.add(node["id"])
                nodes.append(node)
        seen = {(e["source"], e["target"], e["rel"]) for e in edges}
        for edge in result.get("edges") or []:
            key = (edge["source"], edge["target"], edge["rel"])
            if key not in seen:
                seen.add(key)
                edges.append(edge)

    if src:
        merge(python_analyzer.analyze_path(src))
    if rust_scan:
        merge(rust_ingest.ingest_scan_json(rust_scan))
    return {"nodes": nodes, "edges": edges}

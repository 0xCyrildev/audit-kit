"""codegraph CLI — analyse source code and MERGE the result into an engagement graph.

Run from the platform/ directory so ``from core.graph import Graph`` resolves:

    python3 -m codegraph.build --src codegraph           # analyse this layer's own .py
    python3 -m codegraph.build --src /path/to/pyproj --graph examples/sample-graph.json
    python3 -m codegraph.build --rust-scan surface.json  # ingest Rust audit-scan JSON

By default results are merged into an in-memory copy of the graph and a SUMMARY is
printed WITHOUT saving; pass --write to persist (so the sample graph is never
clobbered during tests/demos).

Standard library only (argparse, os, sys).
"""

import argparse
import os
import sys

# Allow running as a module from platform/ (core is a sibling package).
_PLATFORM_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PLATFORM_DIR not in sys.path:
    sys.path.insert(0, _PLATFORM_DIR)

from core.graph import Graph  # noqa: E402

from codegraph import python_analyzer, rust_ingest  # noqa: E402


_DEFAULT_GRAPH = os.path.join(_PLATFORM_DIR, "examples", "sample-graph.json")


def _merge_results(results):
    """Merge several {"nodes":[],"edges":[]} dicts into one."""
    nodes, edges = [], []
    for r in results:
        if not r:
            continue
        nodes.extend(r.get("nodes", []))
        edges.extend(r.get("edges", []))
    return {"nodes": nodes, "edges": edges}


def _count(nodes, node_type):
    return sum(1 for n in nodes if n.get("type") == node_type)


def _edge_count(edges, rel):
    return sum(1 for e in edges if e.get("rel") == rel)


def run(args):
    results = []

    if args.src:
        if not os.path.exists(args.src):
            print("error: --src path does not exist: {}".format(args.src), file=sys.stderr)
            return 2
        # If the tree is Rust-only, point the user at --rust-scan.
        has_py = any(True for _ in python_analyzer._iter_py_files(args.src))
        if has_py:
            results.append(python_analyzer.analyze_path(args.src))
        else:
            rs = [f for f in _iter_all(args.src) if f.endswith(".rs")]
            if rs:
                print("note: --src contains Rust (*.rs) source; Rust needs the "
                      "auditor-tools scanner JSON. Re-run with "
                      "--rust-scan <audit-scan.json>.")
            else:
                print("note: no analysable *.py files found under {}".format(args.src))

    if args.rust_scan:
        if not os.path.exists(args.rust_scan):
            print("error: --rust-scan path does not exist: {}".format(args.rust_scan),
                  file=sys.stderr)
            return 2
        results.append(rust_ingest.ingest_scan_json(args.rust_scan))

    if not results:
        print("nothing to analyse: pass --src <dir> and/or --rust-scan <json>")
        return 1

    merged = _merge_results(results)

    # Merge into the engagement graph (default: sample graph, in memory only).
    graph_path = args.graph or _DEFAULT_GRAPH
    if os.path.exists(graph_path):
        g = Graph.load(graph_path)
    else:
        g = Graph(target="codegraph")
    before_nodes = len(g.nodes)
    before_edges = len(g.edges)
    g.merge(merged)

    _print_summary(merged, g, before_nodes, before_edges, graph_path)

    if args.write:
        g.save(graph_path)
        print("\n[written] merged graph saved to {}".format(graph_path))
    else:
        print("\n[dry-run] not saved (pass --write to persist to {})".format(graph_path))
    return 0


def _iter_all(root):
    if os.path.isfile(root):
        yield root
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "target", "node_modules")]
        for fn in filenames:
            yield os.path.join(dirpath, fn)


def _print_summary(merged, g, before_nodes, before_edges, graph_path):
    nodes = merged["nodes"]
    edges = merged["edges"]
    findings = [n for n in nodes if n.get("type") == "finding"]

    print("codegraph — analysis summary")
    print("=" * 44)
    print("  source_function nodes : {}".format(_count(nodes, "source_function")))
    print("  sink nodes            : {}".format(_count(nodes, "sink")))
    print("  finding nodes         : {}".format(len(findings)))
    print("  calls edges           : {}".format(_edge_count(edges, "calls")))
    print("  reaches edges         : {}".format(_edge_count(edges, "reaches")))
    print("  affects edges         : {}".format(_edge_count(edges, "affects")))
    print("-" * 44)
    print("  merged into {}".format(graph_path))
    print("  graph nodes: {} -> {}".format(before_nodes, len(g.nodes)))
    print("  graph edges: {} -> {}".format(before_edges, len(g.edges)))

    if findings:
        print("-" * 44)
        print("  top findings (untrusted input -> RCE-class sink):")
        for n in findings[:10]:
            p = n.get("props", {})
            print("    [{}] {} {}  {}:{}".format(
                p.get("status", "?"),
                p.get("vuln_class", "?"),
                p.get("cwe", "?"),
                p.get("file", "?"),
                p.get("line", "?"),
            ))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="codegraph.build",
        description="Analyse source code into engagement-graph nodes/edges and "
                    "merge them into an engagement graph (dry-run by default).",
    )
    parser.add_argument("--src", metavar="DIR",
                        help="source tree (or file) to analyse; Python via ast.")
    parser.add_argument("--rust-scan", metavar="JSON", dest="rust_scan",
                        help="path to auditor-tools audit-scan JSON to ingest.")
    parser.add_argument("--graph", metavar="PATH", default=None,
                        help="engagement graph to merge into "
                             "(default: examples/sample-graph.json).")
    parser.add_argument("--write", action="store_true",
                        help="persist the merged graph (default: dry-run, no save).")
    args = parser.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())

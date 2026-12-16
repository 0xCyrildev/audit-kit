"""Enrich a graph JSON document with CVE intelligence.

    streatham cve --graph surface.json                 # offline: show what would be queried
    streatham cve --graph surface.json --online        # query NVD/EPSS/KEV for services
    streatham cve --graph surface.json --online --write

Reads any graph JSON with ``service`` nodes (for example the output of the tool
parsers), maps CVEs onto them as ``cve`` nodes with ``affects`` edges, and ranks
KEV first, then EPSS, then CVSS. Nothing is written without ``--write`` and the
network is never touched without ``--online``.
"""

from __future__ import annotations

import argparse
import json
import sys

from . import enrich, sources


def rank(nodes):
    """KEV first, then EPSS desc, then CVSS desc, then id."""
    def key(node):
        p = node.get("props") or {}
        return (not p.get("kev"), -(p.get("epss") or 0.0),
                -(p.get("cvss") or 0.0), node.get("id", ""))
    return sorted(nodes, key=key)


def _fmt(value, spec):
    return format(value, spec) if value is not None else "-"


def print_summary(result, out=None):
    out = out or sys.stdout
    targets = {}
    for edge in result["edges"]:
        targets.setdefault(edge["source"], []).append(edge["target"])
    out.write("%-18s %5s %7s %-4s %-7s %s\n" % (
        "CVE", "CVSS", "EPSS", "KEV", "PRIO", "AFFECTS"))
    for node in rank(result["nodes"]):
        p = node["props"]
        out.write("%-18s %5s %7s %-4s %-7s %s\n" % (
            node["label"], _fmt(p.get("cvss"), ".1f"), _fmt(p.get("epss"), ".4f"),
            "YES" if p.get("kev") else "no", p.get("priority", "normal"),
            ", ".join(targets.get(node["id"], []))))
        out.write("    match: %s\n" % p.get("product_match"))


def merge_into(graph: dict, result: dict) -> dict:
    """Merge CVE nodes/edges into a plain graph document, idempotently."""
    nodes = graph.setdefault("nodes", [])
    edges = graph.setdefault("edges", [])
    by_id = {node["id"]: node for node in nodes}
    for node in result["nodes"]:
        by_id.setdefault(node["id"], node)
    graph["nodes"] = list(by_id.values())
    seen = {(e.get("source"), e.get("target"), e.get("rel")) for e in edges}
    for edge in result["edges"]:
        key = (edge.get("source"), edge.get("target"), edge.get("rel"))
        if key not in seen:
            seen.add(key)
            edges.append(edge)
    return graph


def services_in(graph: dict) -> list:
    return [n for n in (graph.get("nodes") or []) if n.get("type") == "service"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="streatham cve",
        description="Enrich a graph document's service nodes with CVE intelligence.")
    parser.add_argument("--graph", required=True, help="graph JSON with service nodes")
    parser.add_argument("--online", action="store_true",
                        help="actually query NVD, FIRST EPSS, CISA KEV and OSV")
    parser.add_argument("--api-key", default=None, help="optional NVD API key")
    parser.add_argument("--min-cvss", type=float, default=0.0)
    parser.add_argument("--write", action="store_true", help="merge into --graph (default: dry run)")
    args = parser.parse_args(argv)

    with open(args.graph, "r", encoding="utf-8") as fh:
        graph = json.load(fh)
    services = services_in(graph)
    if not args.online:
        print("offline: %d service node(s) would be queried; pass --online to fetch" % len(services))
        for service in services:
            print("  %s  %s" % (service.get("id"), (service.get("props") or {}).get("product", "")))
        return 0
    result = enrich.enrich_graph(graph, api_key=args.api_key, min_cvss=args.min_cvss)
    print_summary(result)
    if not result["nodes"]:
        print("0 CVEs (no network / sources unreachable)")
    if args.write:
        merge_into(graph, result)
        with open(args.graph, "w", encoding="utf-8") as fh:
            json.dump(graph, fh, indent=2, sort_keys=True)
            fh.write("\n")
        print("merged %d node(s), %d edge(s) into %s" % (
            len(result["nodes"]), len(result["edges"]), args.graph))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""CLI: enrich an engagement graph with live CVE intelligence.

    cd platform/
    python3 -m cveintel.build                       # dry-run on the sample graph
    python3 -m cveintel.build --graph G.json --min-cvss 7 --write

Dry-run by default: prints a ranked summary and leaves the graph file alone.
With ``--write`` the CVE nodes/edges are merged into the graph and saved.
Offline-safe: with no network it reports 0 CVEs and exits 0.
"""

import argparse
import os
import sys

_PLATFORM_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PLATFORM_DIR not in sys.path:
    sys.path.insert(0, _PLATFORM_DIR)

from core.graph import Graph  # noqa: E402
from cveintel import enrich, sources  # noqa: E402

DEFAULT_GRAPH = os.path.join(_PLATFORM_DIR, "examples", "sample-graph.json")


def rank(nodes):
    """KEV first, then EPSS desc, then CVSS desc, then id."""
    def key(node):
        p = node.get("props") or {}
        return (not p.get("kev"), -(p.get("epss") or 0.0),
                -(p.get("cvss") or 0.0), node.get("id", ""))
    return sorted(nodes, key=key)


def _fmt(value, spec):
    return format(value, spec) if value is not None else "-"


def print_summary(result, out=sys.stdout):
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


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python3 -m cveintel.build",
        description="Pull live CVE data (NVD, EPSS, CISA KEV) for the in-scope "
                    "services of an engagement graph.")
    parser.add_argument("--graph", default=DEFAULT_GRAPH,
                        help="graph JSON (default: examples/sample-graph.json)")
    parser.add_argument("--api-key", default=os.environ.get("NVD_API_KEY"),
                        help="optional NVD API key (or env NVD_API_KEY)")
    parser.add_argument("--min-cvss", type=float, default=0.0,
                        help="drop CVEs below this CVSS base score")
    parser.add_argument("--write", action="store_true",
                        help="merge results into the graph file (default: dry-run)")
    args = parser.parse_args(argv)

    try:
        graph = Graph.load(args.graph)
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write("[cveintel] cannot load graph %s: %s\n" % (args.graph, exc))
        return 2

    services = [s for s in graph.nodes_by_type("service") if s.get("scope") != "out"]
    print("[cveintel] graph: %s (target %s) - %d in-scope service(s)%s" % (
        args.graph, graph.target, len(services),
        "" if args.api_key else "; no NVD API key, throttling ~6s between NVD calls"))

    del sources.LAST_ERRORS[:]
    result = enrich.enrich_graph(graph, api_key=args.api_key or None,
                                 min_cvss=args.min_cvss)
    count = len(result["nodes"])
    failed = sorted({e.split(":", 1)[0] for e in sources.LAST_ERRORS})

    if count == 0:
        if failed:
            print("0 CVEs (no network / sources unreachable)")
        else:
            print("0 CVEs matched")
        return 0

    print_summary(result)
    urgent = sum(1 for n in result["nodes"] if n["props"].get("priority") == "urgent")
    print("%d CVE(s), %d urgent (KEV or EPSS >= %.1f), %d affects edge(s)" % (
        count, urgent, enrich.URGENT_EPSS, len(result["edges"])))
    if failed:
        print("note: some sources failed (%s) - enrichment may be incomplete"
              % ", ".join(failed))

    if args.write:
        graph.merge(result)
        graph.save(args.graph)
        print("[cveintel] merged into %s" % args.graph)
    else:
        print("[cveintel] dry-run - nothing written (use --write to merge)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

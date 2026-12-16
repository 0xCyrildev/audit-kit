"""Engagement graph projection.

A read-only view of the store as nodes and edges so a human or another tool can see the shape
of an engagement without re-reading every claim: which claims exist, what they attack, and which
explicit relations connect them (chain links, compound constituents, cross-agent interactions).

Only relations the store already recorded become edges. Nothing is inferred from similarity of
prose, and the graph never carries a status the store did not grant.
"""

from __future__ import annotations

import json
from pathlib import Path

from .util import read_jsonl, utc_now, write_json


def _claim_node(claim: dict) -> dict:
    return {
        "id": claim["id"],
        "kind": "claim",
        "status": claim["status"],
        "claim_type": claim.get("claim_type"),
        "severity": claim.get("severity"),
        "attack_class": claim.get("attack_class"),
        "produced_by": claim.get("produced_by"),
        "component": claim.get("target_component"),
        "asset": claim.get("asset_id"),
        "hypothesis": (claim.get("hypothesis") or "")[:200],
        "checklist_items": list(claim.get("checklist_items") or []),
        "vectors": list(claim.get("vectors") or []),
    }


def _interaction_nodes(path: Path) -> tuple[list, list]:
    if not path.exists():
        return [], []
    try:
        rows = read_jsonl(path)
    except ValueError:
        return [], []
    nodes, edges = [], []
    seen = set()
    for row in rows:
        if row.get("event") != "interaction" or row.get("id") in seen:
            continue
        seen.add(row["id"])
        node = {
            "id": row["id"], "kind": "interaction", "status": "answered" if row.get("answered") else "open",
            "claim": row.get("claim_id"), "from_agent": row.get("from_agent"),
            "to_agent": row.get("to_agent"), "question": (row.get("question") or "")[:200],
        }
        edges.append({"from": row.get("claim_id"), "to": row["id"], "relation": "raised-interaction"})
        nodes.append(node)
    answered = {}
    for row in rows:
        if row.get("event") == "answer" and row.get("interaction_id") in seen:
            answered[row["interaction_id"]] = row
    for node in nodes:
        row = answered.get(node["id"])
        if row:
            node.update({
                "status": "answered", "responder": row.get("responder"),
                "verdict": row.get("verdict"), "basis": row.get("basis"),
            })
    return nodes, edges


def build_graph(store, interactions_path: Path | None = None) -> dict:
    claims = store.all()
    nodes = [_claim_node(claim) for claim in claims]
    known = {claim["id"] for claim in claims}
    edges = []

    def edge(source, target, relation, **props):
        if source in known and target in known:
            edges.append({"from": source, "to": target, "relation": relation, **props})

    for claim in claims:
        if claim.get("claim_type") == "chain_proposal":
            links = claim.get("links") or []
            for index, link in enumerate(links):
                edge(link, claim["id"], "chain-link", order=index)
                if index:
                    edges.append({"from": links[index - 1], "to": link, "relation": "chain-order"})
            for interaction_id in claim.get("interaction_ids") or []:
                edges.append({"from": interaction_id, "to": claim["id"], "relation": "supports-chain"})
        elif claim.get("claim_type") == "compound":
            for constituent in claim.get("constituents") or []:
                edge(constituent, claim["id"], "compound-constituent")

    interaction_nodes, interaction_edges = _interaction_nodes(
        interactions_path or (Path(store.root) / "chain_interactions.jsonl")
    )
    interaction_ids = {node["id"] for node in interaction_nodes}
    nodes.extend(interaction_nodes)
    for row in interaction_edges:
        if row["to"] in interaction_ids:
            edges.append(row)
    edges = [row for row in edges
             if row["from"] in known | interaction_ids and row["to"] in known | interaction_ids]

    statuses: dict = {}
    for node in nodes:
        statuses[node["status"]] = statuses.get(node["status"], 0) + 1
    kinds: dict = {}
    for node in nodes:
        kinds[node["kind"]] = kinds.get(node["kind"], 0) + 1
    return {
        "at": utc_now(),
        "engagement_id": store.engagement_id,
        "nodes": nodes,
        "edges": edges,
        "counts": {"nodes": len(nodes), "edges": len(edges), "by_status": statuses, "by_kind": kinds},
        "note": (
            "Projection of recorded claims and relations only. An edge means the store recorded "
            "the relation, not that the linked claims are confirmed."
        ),
    }


def write_graph(store, root: Path | None = None) -> dict:
    graph = build_graph(store)
    write_json(Path(root or store.root) / "engagement_graph.json", graph)
    return graph


def to_dot(graph: dict) -> str:
    lines = ["digraph engagement {", "  rankdir=LR;"]
    for node in graph["nodes"]:
        if node["kind"] == "claim":
            label = f"{node['id']}\\n{node['status']}\\n{node.get('attack_class') or node.get('claim_type')}"
        else:
            label = f"{node['id']}\\ninteraction\\n{node['status']}"
        lines.append(f'  "{node["id"]}" [label="{label}"];')
    for edge in graph["edges"]:
        lines.append(f'  "{edge["from"]}" -> "{edge["to"]}" [label="{edge["relation"]}"];')
    lines.append("}")
    return "\n".join(lines) + "\n"


def graph_json(graph: dict) -> str:
    return json.dumps(graph, indent=2, sort_keys=True)

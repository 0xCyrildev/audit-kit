"""Engagement Graph core — the "whiteboard" data model.

A Graph is an in-memory collection of nodes and edges that every component of
the Agentic Whiteboard Platform reads from and writes to. It is persisted as a
single JSON object (see CONTRACT.md Section 1).

Design notes:
  * Standard library only (json, datetime).
  * Nodes are deduped by their unique ``id``; re-observing the same node merges
    new props in and keeps the earliest ``first_seen`` timestamp.
  * Edges are deduped by the (source, target, rel) triple.
  * ``to_dict`` always refreshes the ``updated`` timestamp so consumers can tell
    when the graph last changed.
"""

import json
from datetime import datetime, timezone


def _utc_now_iso():
    """Return the current UTC time as an ISO-8601 string with a trailing 'Z'.

    We deliberately emit the '...Z' form (not '+00:00') to match the timestamps
    used throughout the contract and the sample graph.
    """
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Graph:
    """The engagement graph / whiteboard.

    Attributes:
        target: the engagement target name (e.g. "shop.example.com").
        created: ISO-8601 UTC timestamp of first creation.
        nodes: dict mapping node id -> node dict.
        edges: list of edge dicts {"source", "target", "rel"}.
    """

    def __init__(self, target=None, created=None):
        self.target = target
        # Preserve an existing creation time if supplied (e.g. from load),
        # otherwise stamp a fresh one now.
        self.created = created or _utc_now_iso()
        # nodes kept in an ordered dict keyed by id for O(1) dedupe/lookup.
        self.nodes = {}
        # edges kept as a list; dedupe handled in add_edge.
        self.edges = []

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    @classmethod
    def load(cls, path):
        """Load a graph from a JSON file at ``path`` and return a Graph."""
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)

        g = cls(target=data.get("target"), created=data.get("created"))

        # Upsert every node so we reuse the same validation/dedupe path that
        # live tooling uses, rather than trusting the file blindly.
        for node in data.get("nodes", []):
            g.upsert_node(node)

        # Rebuild edges (with dedupe).
        for edge in data.get("edges", []):
            g.add_edge(edge["source"], edge["target"], edge["rel"])

        return g

    def save(self, path):
        """Serialize the graph to ``path`` as pretty-printed JSON."""
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2, sort_keys=False)
            fh.write("\n")

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------
    def upsert_node(self, node_dict):
        """Insert or merge a node.

        Dedupe is by ``id``. On a repeat observation we:
          * merge the incoming ``props`` over the existing props,
          * keep the EARLIEST ``first_seen``,
          * update label/scope/source_tool if the incoming node provides them.

        Raises:
            ValueError: if the node has no ``id`` or no ``type``.
        """
        if not isinstance(node_dict, dict):
            raise ValueError("node must be a dict")

        node_id = node_dict.get("id")
        node_type = node_dict.get("type")
        if not node_id:
            raise ValueError("node is missing required 'id'")
        if not node_type:
            raise ValueError("node is missing required 'type'")

        # Work on a shallow copy so we never mutate the caller's dict.
        incoming = dict(node_dict)

        # Ensure every node carries a first_seen timestamp.
        if not incoming.get("first_seen"):
            incoming["first_seen"] = _utc_now_iso()

        existing = self.nodes.get(node_id)
        if existing is None:
            # Brand new node — store a normalized copy.
            self.nodes[node_id] = {
                "id": node_id,
                "type": node_type,
                "label": incoming.get("label", node_id),
                "scope": incoming.get("scope", "unknown"),
                "props": dict(incoming.get("props") or {}),
                "first_seen": incoming["first_seen"],
                "source_tool": incoming.get("source_tool", "manual"),
            }
            return self.nodes[node_id]

        # --- Merge path: node already known ---
        # Merge props (incoming values win on conflict).
        merged_props = dict(existing.get("props") or {})
        merged_props.update(incoming.get("props") or {})
        existing["props"] = merged_props

        # Keep the earliest first_seen (string ISO timestamps sort lexically).
        if incoming["first_seen"] < existing.get("first_seen", incoming["first_seen"]):
            existing["first_seen"] = incoming["first_seen"]

        # Update descriptive fields only when the incoming node supplies them.
        if incoming.get("label"):
            existing["label"] = incoming["label"]
        if incoming.get("scope"):
            existing["scope"] = incoming["scope"]
        if incoming.get("source_tool"):
            existing["source_tool"] = incoming["source_tool"]

        return existing

    def add_edge(self, source_id, target_id, rel):
        """Add a directed edge, skipping exact duplicates.

        Returns the edge dict (existing or newly created).
        """
        for edge in self.edges:
            if (
                edge["source"] == source_id
                and edge["target"] == target_id
                and edge["rel"] == rel
            ):
                return edge  # already present, no duplicate

        edge = {"source": source_id, "target": target_id, "rel": rel}
        self.edges.append(edge)
        return edge

    def merge(self, parsed):
        """Merge a parser result ``{"nodes": [...], "edges": [...]}``.

        Every node is upserted and every edge added (both deduped). This is the
        single entry point tool parsers feed into after producing their output.
        """
        if not parsed:
            return
        for node in parsed.get("nodes", []):
            self.upsert_node(node)
        for edge in parsed.get("edges", []):
            self.add_edge(edge["source"], edge["target"], edge["rel"])

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    def nodes_by_type(self, t):
        """Return a list of nodes whose ``type`` equals ``t``."""
        return [n for n in self.nodes.values() if n.get("type") == t]

    def neighbors(self, node_id):
        """Return nodes directly connected to ``node_id`` (either direction)."""
        neighbor_ids = set()
        for edge in self.edges:
            if edge["source"] == node_id:
                neighbor_ids.add(edge["target"])
            elif edge["target"] == node_id:
                neighbor_ids.add(edge["source"])
        return [self.nodes[nid] for nid in neighbor_ids if nid in self.nodes]

    def in_scope(self):
        """Return nodes that are not explicitly out of scope.

        Scope is a hard boundary: anything marked ``scope: "out"`` is excluded.
        Nodes marked "in" or "unknown" are returned.
        """
        return [n for n in self.nodes.values() if n.get("scope") != "out"]

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------
    def to_dict(self):
        """Return the graph as a plain dict, refreshing ``updated`` to now."""
        return {
            "target": self.target,
            "created": self.created,
            "updated": _utc_now_iso(),
            "nodes": list(self.nodes.values()),
            "edges": list(self.edges),
        }

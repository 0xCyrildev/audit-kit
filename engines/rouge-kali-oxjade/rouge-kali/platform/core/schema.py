"""Engagement Graph schema constants and helpers.

This module is the single place that defines the vocabulary used across the
whole Agentic Whiteboard Platform (see CONTRACT.md Section 1). Every other
component imports these constants so that node types, edge relations, finding
statuses and severities stay consistent no matter which tool produced the data.

Standard library only.
"""

# ---------------------------------------------------------------------------
# Node types — the kinds of "things" that can appear on the whiteboard.
# Order is intentional: roughly recon surface -> credentials -> findings.
# ---------------------------------------------------------------------------
NODE_TYPES = [
    "host",
    "domain",
    "subdomain",
    "service",
    "port",
    "endpoint",
    "parameter",
    "user",
    "credential",
    "hash",
    "token",
    "finding",
    "cve",
    "source_function",
]

# ---------------------------------------------------------------------------
# Edge relations — how two nodes relate to each other.
# ---------------------------------------------------------------------------
EDGE_RELS = [
    "runs-on",         # service runs-on host
    "hosts",           # host hosts domain/service
    "reachable-unauth",# endpoint reachable without authentication
    "works-on",        # credential works-on service/host
    "pivots-to",       # host/credential pivots-to another host
    "chains-to",       # finding chains-to another finding (exploit chain)
    "derived-from",    # node derived-from another (e.g. hash derived-from cred)
    "affects",         # finding affects an endpoint/service/host
    "exposes",         # service exposes endpoint/parameter
]

# ---------------------------------------------------------------------------
# Finding lifecycle status. Only "confirmed" carries trusted severity.
# ---------------------------------------------------------------------------
FINDING_STATUS = [
    "confirmed",
    "unconfirmed",
    "theoretical",
    "rejected",
]

# ---------------------------------------------------------------------------
# Severity ladder, lowest to highest.
# ---------------------------------------------------------------------------
SEVERITIES = [
    "info",
    "low",
    "medium",
    "high",
    "critical",
]


def make_id(node_type, *parts):
    """Build a canonical node id of the form "<type>:<part1>:<part2>:...".

    Examples:
        make_id("host", "10.0.0.5")            -> "host:10.0.0.5"
        make_id("service", "10.0.0.5", 443)    -> "service:10.0.0.5:443"

    All parts are stringified so callers can pass ints (ports) freely.
    """
    segments = [str(node_type)]
    segments.extend(str(p) for p in parts)
    return ":".join(segments)

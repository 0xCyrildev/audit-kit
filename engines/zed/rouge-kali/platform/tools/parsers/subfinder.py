"""Parser for subfinder JSON-lines output (-oJ).

Each line is one JSON object describing a discovered subdomain, e.g.
``{"host": "api.example.com", "source": "crtsh"}``. Emits one subdomain node
per host and a host node where the record carries a resolved IP address,
conforming to CONTRACT.md Section 1.
"""
import json

SOURCE_TOOL = "subfinder"


def parse(path):
    """Parse a subfinder json-lines file into {"nodes": [...], "edges": [...]}."""
    nodes = []
    edges = []
    seen = set()

    def add_node(node):
        if node["id"] in seen:
            return
        seen.add(node["id"])
        nodes.append(node)

    try:
        fh = open(path, "r")
    except (FileNotFoundError, OSError):
        return {"nodes": nodes, "edges": edges}

    with fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue

            host = rec.get("host") or rec.get("subdomain") or rec.get("input")
            if not host:
                continue

            source = rec.get("source")
            sub_id = "subdomain:%s" % host
            sub_props = {"host": host}
            if source:
                sub_props["source"] = source
            add_node({
                "id": sub_id,
                "type": "subdomain",
                "label": host,
                "scope": "unknown",
                "props": sub_props,
                "source_tool": SOURCE_TOOL,
            })

            # When subfinder resolved the subdomain, emit a host node and link it.
            ip = rec.get("ip") or rec.get("a")
            if isinstance(ip, list):
                ip = ip[0] if ip else None
            if ip:
                host_id = "host:%s" % ip
                add_node({
                    "id": host_id,
                    "type": "host",
                    "label": str(ip),
                    "scope": "unknown",
                    "props": {"ip": ip},
                    "source_tool": SOURCE_TOOL,
                })
                edges.append({
                    "source": sub_id,
                    "target": host_id,
                    "rel": "runs-on",
                })

    return {"nodes": nodes, "edges": edges}

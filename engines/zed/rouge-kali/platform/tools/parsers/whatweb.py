"""Parser for whatweb JSON log output (--log-json).

whatweb --log-json writes a JSON array of records like::

    [{"target": "https://web.example.com", "http_status": 200,
      "plugins": {"nginx": {...}, "Country": {...}, "JQuery": {...}}}]

Emits one endpoint node per target with the HTTP status and a technology list
drawn from the plugin names, conforming to CONTRACT.md Section 1.
"""
import json

SOURCE_TOOL = "whatweb"


def parse(path):
    """Parse a whatweb --log-json file into {"nodes": [...], "edges": [...]}."""
    nodes = []
    edges = []
    seen = set()

    try:
        fh = open(path, "r")
    except (FileNotFoundError, OSError):
        return {"nodes": nodes, "edges": edges}

    with fh:
        try:
            data = json.load(fh)
        except ValueError:
            return {"nodes": nodes, "edges": edges}

    # whatweb normally writes a JSON array, but tolerate a single object too.
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return {"nodes": nodes, "edges": edges}

    for rec in data:
        if not isinstance(rec, dict):
            continue
        target = rec.get("target") or rec.get("url")
        if not target:
            continue

        endpoint_id = "endpoint:%s" % target
        if endpoint_id in seen:
            continue
        seen.add(endpoint_id)

        status = rec.get("http_status") or rec.get("status")

        plugins = rec.get("plugins") or {}
        if isinstance(plugins, dict):
            tech = sorted(plugins.keys())
        elif isinstance(plugins, list):
            tech = [str(p) for p in plugins]
        else:
            tech = []

        props = {
            "status": status,
            "tech": tech,
        }

        label = target
        if status is not None:
            label = "%s [%s]" % (target, status)

        nodes.append({
            "id": endpoint_id,
            "type": "endpoint",
            "label": label,
            "scope": "unknown",
            "props": props,
            "source_tool": SOURCE_TOOL,
        })

    return {"nodes": nodes, "edges": edges}

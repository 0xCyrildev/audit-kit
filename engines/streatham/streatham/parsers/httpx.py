"""Parser for httpx JSON-lines output (-json).

Each line is one JSON object describing a probed URL. Emits one endpoint node
per URL, conforming to CONTRACT.md Section 1.
"""
import json

SOURCE_TOOL = "httpx"


def parse(path):
    """Parse an httpx json-lines file into {"nodes": [...], "edges": [...]}."""
    nodes = []
    edges = []
    seen = set()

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

            url = rec.get("url") or rec.get("input") or rec.get("host")
            if not url:
                continue

            endpoint_id = "endpoint:%s" % url
            if endpoint_id in seen:
                continue
            seen.add(endpoint_id)

            status = rec.get("status_code") or rec.get("status-code") or rec.get("status")
            webserver = rec.get("webserver") or rec.get("server")
            tech = rec.get("tech") or rec.get("technologies") or rec.get("technology")
            title = rec.get("title")

            props = {
                "status": status,
                "webserver": webserver,
                "tech": tech,
            }
            if title:
                props["title"] = title

            label_bits = [url]
            if status is not None:
                label_bits.append("[%s]" % status)
            label = " ".join(str(b) for b in label_bits)

            nodes.append({
                "id": endpoint_id,
                "type": "endpoint",
                "label": label,
                "scope": "unknown",
                "props": props,
                "source_tool": SOURCE_TOOL,
            })

    return {"nodes": nodes, "edges": edges}

"""Parser for ffuf JSON output (-of json).

ffuf writes a single JSON object with a "results" array of hits. Emits one
endpoint node per result, conforming to CONTRACT.md Section 1.
"""
import json

SOURCE_TOOL = "ffuf"


def parse(path):
    """Parse an ffuf -of json file into {"nodes": [...], "edges": [...]}."""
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

    if not isinstance(data, dict):
        return {"nodes": nodes, "edges": edges}

    results = data.get("results") or []
    if not isinstance(results, list):
        return {"nodes": nodes, "edges": edges}

    for res in results:
        if not isinstance(res, dict):
            continue
        url = res.get("url")
        if not url and isinstance(res.get("input"), dict):
            url = res["input"].get("FUZZ")
        if not url:
            continue

        endpoint_id = "endpoint:%s" % url
        if endpoint_id in seen:
            continue
        seen.add(endpoint_id)

        status = res.get("status")
        length = res.get("length")
        words = res.get("words")
        props = {
            "status": status,
            "length": length,
            "words": words,
        }

        label = url
        if status is not None:
            label = "%s [%s]" % (url, status)

        nodes.append({
            "id": endpoint_id,
            "type": "endpoint",
            "label": label,
            "scope": "unknown",
            "props": props,
            "source_tool": SOURCE_TOOL,
        })

    return {"nodes": nodes, "edges": edges}

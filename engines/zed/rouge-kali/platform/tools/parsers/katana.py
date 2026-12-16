"""Parser for katana JSON-lines output (-json / -jsonl).

Each line is one JSON object describing a crawled URL. katana versions differ
in shape: the URL may be a top-level ``endpoint``/``url`` string, or nested
under ``request.endpoint``/``request.url``. Emits one endpoint node per URL,
conforming to CONTRACT.md Section 1.
"""
import json

SOURCE_TOOL = "katana"


def _extract_url(rec):
    url = rec.get("endpoint") or rec.get("url")
    if url:
        return url
    req = rec.get("request")
    if isinstance(req, dict):
        return req.get("endpoint") or req.get("url")
    return None


def parse(path):
    """Parse a katana json-lines file into {"nodes": [...], "edges": [...]}."""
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

            url = _extract_url(rec)
            if not url:
                continue

            endpoint_id = "endpoint:%s" % url
            if endpoint_id in seen:
                continue
            seen.add(endpoint_id)

            method = rec.get("method")
            if not method and isinstance(rec.get("request"), dict):
                method = rec["request"].get("method")
            status = rec.get("status_code") or rec.get("status-code")
            if status is None and isinstance(rec.get("response"), dict):
                status = rec["response"].get("status_code")

            props = {"url": url}
            if method:
                props["method"] = method
            if status is not None:
                props["status"] = status

            nodes.append({
                "id": endpoint_id,
                "type": "endpoint",
                "label": url,
                "scope": "unknown",
                "props": props,
                "source_tool": SOURCE_TOOL,
            })

    return {"nodes": nodes, "edges": edges}

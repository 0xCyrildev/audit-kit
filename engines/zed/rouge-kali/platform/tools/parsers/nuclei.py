"""Parser for nuclei JSON-lines output (-jsonl).

Each line is one JSON finding. Emits a finding node per line and an "affects"
edge from the finding to the host/endpoint it was found on, conforming to
CONTRACT.md Section 1.
"""
import json

SOURCE_TOOL = "nuclei"

_VALID_SEVERITY = {"info", "low", "medium", "high", "critical"}


def _map_severity(sev):
    if not sev:
        return "info"
    sev = str(sev).strip().lower()
    if sev in _VALID_SEVERITY:
        return sev
    # nuclei occasionally emits "unknown"/"none" etc. -> treat as info.
    return "info"


def parse(path):
    """Parse a nuclei jsonl file into {"nodes": [...], "edges": [...]}."""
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

            template_id = rec.get("template-id") or rec.get("templateID") or rec.get("template_id") or "unknown"
            host = rec.get("host") or rec.get("matched-at") or rec.get("matched_at") or rec.get("url") or "unknown"
            matched = rec.get("matched-at") or rec.get("matched_at") or host

            info = rec.get("info") or {}
            if not isinstance(info, dict):
                info = {}
            severity = _map_severity(info.get("severity") or rec.get("severity"))
            name = info.get("name") or template_id

            # Extract CWE if present (nuclei stores under info.classification).
            cwe = None
            classification = info.get("classification") or {}
            if isinstance(classification, dict):
                cwe_val = classification.get("cwe-id") or classification.get("cwe_id")
                if isinstance(cwe_val, list):
                    cwe = ",".join(str(c) for c in cwe_val) if cwe_val else None
                elif cwe_val:
                    cwe = str(cwe_val)

            finding_id = "finding:%s:%s" % (template_id, host)
            if finding_id in seen:
                continue
            seen.add(finding_id)

            props = {
                "severity": severity,
                "status": "unconfirmed",
                "evidence": matched,
            }
            if cwe:
                props["cwe"] = cwe

            nodes.append({
                "id": finding_id,
                "type": "finding",
                "label": name,
                "scope": "unknown",
                "props": props,
                "source_tool": SOURCE_TOOL,
            })

            # Link the finding to whatever it affects. Prefer an endpoint id if
            # the host looks like a URL, otherwise a bare host id.
            if "://" in str(host):
                target_id = "endpoint:%s" % host
            else:
                target_id = "host:%s" % host
            edges.append({
                "source": finding_id,
                "target": target_id,
                "rel": "affects",
            })

    return {"nodes": nodes, "edges": edges}

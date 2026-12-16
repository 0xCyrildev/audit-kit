"""Parser for trufflehog JSON-lines output (--json).

Each line is one secret finding. trufflehog records look like::

    {"DetectorName": "AWS", "Raw": "AKIA...SECRET", "Verified": true,
     "SourceMetadata": {"Data": {"Git": {"repository": "https://github.com/x/y",
       "file": "config.py", "line": 42}}}}

Emits one finding node per secret (id "finding:secret:<detector>:<n>") with
severity "high", status "unconfirmed", cwe "CWE-798" (hard-coded credentials),
and a REDACTED/truncated locator as evidence. The raw secret value is NEVER
stored anywhere in the graph. When the source location is determinable, an
"affects" edge links the finding to the repo (endpoint) or file node.

Conforms to CONTRACT.md Section 1.
"""
import json

SOURCE_TOOL = "trufflehog"


def _dig(d, *keys):
    """Walk a nested dict by keys, returning None on any miss."""
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _source_location(rec):
    """Return (repo, file, line) from SourceMetadata, any may be None.

    Handles the common trufflehog source kinds (Git, Github, Filesystem) nested
    under SourceMetadata.Data.<Kind>.
    """
    data = _dig(rec, "SourceMetadata", "Data")
    if not isinstance(data, dict):
        return None, None, None
    for _kind, info in data.items():
        if not isinstance(info, dict):
            continue
        repo = info.get("repository") or info.get("repo") or info.get("link")
        f = info.get("file") or info.get("path") or info.get("filename")
        line = info.get("line")
        if repo or f or line is not None:
            return repo, f, line
    return None, None, None


def parse(path):
    """Parse a trufflehog --json file into {"nodes": [...], "edges": [...]}."""
    nodes = []
    edges = []

    try:
        fh = open(path, "r")
    except (FileNotFoundError, OSError):
        return {"nodes": nodes, "edges": edges}

    n = 0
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

            detector = (rec.get("DetectorName") or rec.get("detector_name")
                        or rec.get("Detector") or "unknown")
            # Normalize detector for a clean id segment.
            detector_id = str(detector).strip().replace(":", "_").replace(" ", "_") or "unknown"

            n += 1
            finding_id = "finding:secret:%s:%s" % (detector_id, n)

            repo, f, line_no = _source_location(rec)

            # Build a REDACTED locator for evidence. We deliberately never read
            # or store rec["Raw"] (the actual secret value).
            loc_parts = []
            if repo:
                loc_parts.append(str(repo))
            if f:
                loc_parts.append(str(f))
            if line_no is not None:
                loc_parts.append("line %s" % line_no)
            locator = ":".join(loc_parts) if loc_parts else "unknown location"
            verified = bool(rec.get("Verified") or rec.get("verified"))
            evidence = "[REDACTED %s secret] at %s%s" % (
                detector, locator, " (verified)" if verified else "")

            props = {
                "severity": "high",
                "status": "unconfirmed",
                "cwe": "CWE-798",
                "evidence": evidence,
                "detector": str(detector),
                "verified": verified,
            }

            nodes.append({
                "id": finding_id,
                "type": "finding",
                "label": "%s secret" % detector,
                "scope": "unknown",
                "props": props,
                "source_tool": SOURCE_TOOL,
            })

            # Link to a repo (endpoint) node, or a file endpoint, when known.
            target_id = None
            if repo:
                target_id = "endpoint:%s" % repo
            elif f:
                target_id = "endpoint:%s" % f
            if target_id:
                edges.append({
                    "source": finding_id,
                    "target": target_id,
                    "rel": "affects",
                })

    return {"nodes": nodes, "edges": edges}

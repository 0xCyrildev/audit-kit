"""Ingest the EXISTING Rust scanner (audit-scan) output into the engagement graph.

The repo already ships a syn-based static-analysis CLI at
``auditor/tools/auditor-tools`` whose ``audit-scan`` binary emits one JSON object
describing a Rust codebase's "risky surface" (see its README "JSON schema"):

    { "root", "files_scanned",
      "instructions":     [ {name, file, line, args:[{name, ty}]} ],
      "functions":        [ {name, file, line, pub} ],
      "arithmetic_sites": [ {file, line, op, snippet} ],
      "panic_sites":      [ {file, line, kind, snippet} ],
      "unsafe_blocks":    [ {file, line} ],
      "cpi_sites":        [ {file, line, kind, snippet} ], ... }

We do NOT build or run the Rust tool here -- we just ``json.load`` such a file and
map it into the shared graph vocabulary:

    instruction / function  -> source_function node
    arithmetic/panic/unsafe/cpi site -> sink node (cwe/vuln_class from
        schema_ext.RUST_SINKS), with a ``reaches`` edge from the nearest preceding
        function in the SAME file (if determinable), else a loose sink node.

Every emitted node sets ``source_tool`` to ``"codegraph"``.

Standard library only (json).
"""

import json

from . import schema_ext

SOURCE_TOOL = "codegraph"

# The site arrays we turn into sink nodes, and the function-like arrays.
_SITE_KEYS = ("arithmetic_sites", "panic_sites", "unsafe_blocks", "cpi_sites")
_FUNC_KEYS = ("instructions", "functions")


def _rel(path):
    """A short display path; the scanner already emits per-file paths."""
    return path or "<unknown>"


def _func_id(relpath, name, line):
    return "source_function:{}:{}:{}".format(relpath, name, line)


def _collect_functions(scan):
    """Emit source_function nodes and return a per-file index of (line, id)."""
    nodes = []
    by_file = {}  # relpath -> sorted list of (line, func_id)
    for key in _FUNC_KEYS:
        for fn in scan.get(key, []) or []:
            relpath = _rel(fn.get("file"))
            name = fn.get("name", "<anon>")
            line = int(fn.get("line", 0) or 0)
            fid = _func_id(relpath, name, line)
            args = [a.get("name") for a in (fn.get("args") or []) if isinstance(a, dict)]
            nodes.append({
                "id": fid,
                "type": "source_function",
                "label": name,
                "scope": "unknown",
                "props": {
                    "file": relpath,
                    "line": line,
                    "args": args,
                    "is_entry": (key == "instructions"),  # program instructions = entry
                    "kind": key[:-1],  # "instruction" / "function"
                },
                "source_tool": SOURCE_TOOL,
            })
            by_file.setdefault(relpath, []).append((line, fid))
    for relpath in by_file:
        by_file[relpath].sort()
    return nodes, by_file


def _nearest_function(by_file, relpath, line):
    """Return the id of the nearest function at or before ``line`` in ``relpath``."""
    candidates = by_file.get(relpath)
    if not candidates:
        return None
    best = None
    for fline, fid in candidates:
        if fline <= line:
            best = fid
        else:
            break
    # If no function precedes the site, fall back to the first in the file.
    if best is None and candidates:
        best = candidates[0][1]
    return best


def ingest_scan_json(path):
    """Read an audit-scan JSON file at ``path``; return {"nodes":[...],"edges":[...]}.

    ``path`` may be a filesystem path (str) to a JSON file.
    """
    with open(path, "r", encoding="utf-8") as fh:
        scan = json.load(fh)
    return ingest_scan_obj(scan)


def ingest_scan_obj(scan):
    """Same as ingest_scan_json but takes an already-parsed dict (handy for tests)."""
    nodes = []
    edges = []
    seen_sinks = set()

    func_nodes, by_file = _collect_functions(scan)
    nodes.extend(func_nodes)

    for key in _SITE_KEYS:
        meta = schema_ext.RUST_SINKS[key]
        for site in scan.get(key, []) or []:
            relpath = _rel(site.get("file"))
            line = int(site.get("line", 0) or 0)
            kind = site.get("kind")  # present on panic/cpi sites
            snippet = site.get("snippet", "") or ""
            sink_id = "sink:{}:{}".format(relpath, line)
            if sink_id not in seen_sinks:
                seen_sinks.add(sink_id)
                label = meta["label"] if not kind else "{} ({})".format(meta["label"], kind)
                nodes.append({
                    "id": sink_id,
                    "type": "sink",
                    "label": label,
                    "scope": "unknown",
                    "props": {
                        "cwe": meta["cwe"],
                        "vuln_class": meta["vuln_class"],
                        "snippet": snippet,
                        "label": label,
                        "file": relpath,
                        "line": line,
                        "category": key,
                    },
                    "source_tool": SOURCE_TOOL,
                })
            near = _nearest_function(by_file, relpath, line)
            if near is not None:
                edges.append({"source": near, "target": sink_id, "rel": "reaches"})

    return {"nodes": nodes, "edges": edges}

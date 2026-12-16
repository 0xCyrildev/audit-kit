"""Variant sweep: after one confirmed finding, find every other instance of its cause.

A finding is usually the first manifestation of a construct, not a unique accident. The sweep
names the construct (a regex or literal supplied by the triager), enumerates every occurrence in
the target, and classifies each site as unclassified until an auditor reads it. The known site is
included without being singled out: if the sweep cannot find the bug it was launched from, the
sweep is not calibrated and its silence means nothing.

Nothing here reads a severity or a verdict. A sweep produces work, never a finding.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import properties as P
from .surface import SOURCE_LANGS
from .util import read_json, utc_now

MAX_HITS = 400


def _files(manifest: dict, target_root: Path) -> list[str]:
    out = []
    for node in (manifest or {}).get("files") or []:
        if node.get("props", {}).get("lang") not in SOURCE_LANGS:
            continue
        rel = node["label"]
        if (target_root / rel).is_file():
            out.append(rel)
    return out


def occurrences(target_root, pattern: str, files: list[str], flags=0) -> list:
    regex = re.compile(pattern, flags)
    root = Path(target_root)
    hits = []
    for rel in files:
        try:
            lines = (root / rel).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for number, line in enumerate(lines, 1):
            match = regex.search(line)
            if not match:
                continue
            hits.append({
                "path": rel, "line": number,
                "text": line.strip()[:240],
                "match": match.group(0)[:120],
            })
            if len(hits) >= MAX_HITS:
                return hits
    return hits


def calibrated(hits: list, claim: dict) -> bool:
    """True when the sweep found at least one site the claim already cites."""
    refs = {str(item.get("ref") or "") for item in claim.get("evidence") or []
            if isinstance(item, dict)}
    for hit in hits:
        if f"{hit['path']}:{hit['line']}" in refs:
            return True
    return False


def render(name: str, pattern: str, claim: dict | None, hits: list) -> str:
    lines = [
        "# Variant sweep", "",
        f"- **Construct**: `{pattern}`",
        f"- **At**: {utc_now()}",
        f"- **Hits**: {len(hits)}",
        f"- **Calibrated**: {'yes' if claim and calibrated(hits, claim) else 'no'}",
    ]
    if claim:
        lines.append(f"- **Origin claim**: {claim['id']} — {claim.get('hypothesis', '')[:160]}")
    lines += ["", "| # | Site | Match | Verdict |", "|---|---|---|---|"]
    for index, hit in enumerate(hits, 1):
        text = str(hit["match"]).replace("|", "\\|")
        lines.append(f"| {index} | `{hit['path']}:{hit['line']}` | `{text}` | unclassified |")
    lines += [
        "", "Every site starts unclassified. A site becomes `safe` or `vulnerable` only when an",
        "auditor reads it and reports a citation; the sweep itself classifies nothing.", "",
    ]
    return "\n".join(lines)


def run(orch, pattern: str, claim_id: str | None = None, name: str | None = None,
        apply: bool = False, max_hits: int = MAX_HITS) -> dict:
    if not pattern or len(pattern) < 3:
        raise ValueError("a sweep needs a construct: a literal or regular expression of length >= 3")
    target_root = orch.target_root
    if target_root is None:
        raise ValueError("a sweep needs a configured target root")
    manifest = read_json(Path(orch.root) / "target_manifest.json", None)
    if not isinstance(manifest, dict):
        from .surface import build_manifest
        manifest = build_manifest(target_root)
    files = _files(manifest, Path(target_root))
    hits = occurrences(target_root, pattern, files)[:max_hits]
    claim = orch.store.get(claim_id) if claim_id else None
    slug = name or re.sub(r"[^a-z0-9]+", "-", pattern.lower()).strip("-")[:40] or "sweep"
    directory = Path(orch.root) / "sweeps"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"SWEEP-{slug}.md"
    path.write_text(render(slug, pattern, claim, hits), encoding="utf-8")
    added = []
    if apply:
        items = []
        for hit in hits:
            # The line belongs in the text: two hits of the same construct in one file are
            # two sites, and an item that names only the file cannot send an auditor to one.
            items.append({
                "list": "code_location",
                "text": (f"sweep hit {hit['match']!r} at {hit['path']}:{hit['line']} — "
                         "classify its reachability"),
                "path": hit["path"], "line": hit["line"], "symbol": None,
                "risk": 4, "source": f"sweep:{slug}",
            })
        result = P.append_many(orch.root, items, target_root=target_root)
        added = [row["id"] for row in result["stored"]]
    return {
        "sweep": str(path),
        "construct": pattern,
        "hits": len(hits),
        "files_scanned": len(files),
        "calibrated": bool(claim and calibrated(hits, claim)),
        "origin": claim_id,
        "added_items": added,
    }

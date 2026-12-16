"""Target surface inventory.

A manifest of the target tree as graph-ready nodes, so an engagement can measure
coverage against what exists instead of against prose. Nodes follow the same shape the
tool parsers emit (``id``/``type``/``label``/``scope``/``props``/``source_tool``), so parsed
tool output can be merged into the same document later.

Nothing here executes the target or grants it scope: every node is ``scope: unknown`` and a
file node is a place to look, never a finding. The manifest is an integrity record too -
each file carries its size and SHA-256, so two passes can say whether the target moved.
"""

from __future__ import annotations

import os
from pathlib import Path

from .errors import ValidationError
from .util import append_jsonl, read_jsonl, sha256_file, utc_now

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "dist", "build", "target", ".next",
    "coverage", "__pycache__", ".venv", "venv", "vendor", ".cache", ".turbo",
}

LANG_BY_SUFFIX = {
    ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".rs": "rust", ".sol": "solidity", ".move": "move",
    ".sql": "sql", ".py": "python", ".go": "go", ".java": "java", ".rb": "ruby",
    ".php": "php", ".sh": "shell", ".bash": "shell",
    ".yml": "yaml", ".yaml": "yaml", ".toml": "toml", ".json": "json",
    ".md": "markdown", ".html": "html", ".css": "css",
}

# Languages whose files a claim can cite as code evidence. Docs/config are listed too:
# they are still surface, just not source.
SOURCE_LANGS = {"typescript", "javascript", "rust", "solidity", "move", "sql", "python",
                "go", "java", "ruby", "php", "shell"}


def _lang(path: Path) -> str | None:
    return LANG_BY_SUFFIX.get(path.suffix.lower())


def _module(rel: str) -> str:
    return rel.split("/", 1)[0] if "/" in rel else "."


def build_manifest(root: Path, with_hashes: bool = True) -> dict:
    """Walk ``root`` and return ``{root, at, files: [...], counts: {...}}``.

    Only files with a known language suffix are listed; binaries and assets are skipped.
    """
    root = Path(root)
    if not root.is_dir():
        raise ValueError(f"target root is not a directory: {root}")
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")
        )
        for name in sorted(filenames):
            path = Path(dirpath) / name
            lang = _lang(path)
            if lang is None:
                continue
            try:
                size = path.stat().st_size
            except OSError:
                continue
            rel = path.relative_to(root).as_posix()
            props = {"lang": lang, "bytes": size, "module": _module(rel)}
            if with_hashes:
                props["sha256"] = sha256_file(path)
            files.append({
                "id": f"file:{rel}", "type": "file", "label": rel, "scope": "unknown",
                "props": props, "source_tool": "surface",
            })

    by_lang: dict = {}
    by_module: dict = {}
    for node in files:
        lang = node["props"]["lang"]
        by_lang[lang] = by_lang.get(lang, 0) + 1
        module = node["props"]["module"]
        bucket = by_module.setdefault(module, {"files": 0, "source_files": 0, "bytes": 0})
        bucket["files"] += 1
        bucket["bytes"] += node["props"]["bytes"]
        if lang in SOURCE_LANGS:
            bucket["source_files"] += 1
    return {
        "root": str(root.resolve()),
        "at": utc_now(),
        "files": files,
        "counts": {
            "files": len(files),
            "source_files": sum(1 for n in files if n["props"]["lang"] in SOURCE_LANGS),
            "bytes": sum(n["props"]["bytes"] for n in files),
            "by_lang": dict(sorted(by_lang.items())),
            "by_module": dict(sorted(by_module.items())),
        },
        "note": (
            "Inventory only: every node is scope-unknown and this grants nothing. "
            "Use it to measure which target files an engagement actually cited."
        ),
    }


def merge(manifest: dict, parsed: dict) -> dict:
    """Merge a parser document (nodes/edges) into a manifest, idempotently."""
    nodes = manifest.setdefault("files", [])
    by_id = {node["id"]: node for node in nodes}
    for node in parsed.get("nodes") or []:
        if node.get("id") and node["id"] not in by_id:
            by_id[node["id"]] = node
            nodes.append(node)
    edges = manifest.setdefault("edges", [])
    seen = {(e.get("source"), e.get("target"), e.get("rel")) for e in edges}
    for edge in parsed.get("edges") or []:
        key = (edge.get("source"), edge.get("target"), edge.get("rel"))
        if key not in seen:
            seen.add(key)
            edges.append(edge)
    return manifest


REVIEW_FILE = "review.jsonl"


def record_review(root, role: str, paths, note: str, target_root=None,
                  manifest: dict | None = None) -> dict:
    """Append an explicit 'these target files were read, and this is why no claim came of it'.

    Coverage should not be a guess: a path is either cited by a claim or recorded here.
    A directory prefix expands to the manifest files under it.
    """
    if not isinstance(note, str) or len(note.strip()) < 20:
        raise ValidationError(
            "review note must say what was read and why it produced no claim (>=20 chars)"
        )
    if not paths:
        raise ValidationError("review needs at least one path")
    known = {node["label"] for node in (manifest or {}).get("files") or []}
    selected = []
    for raw in paths:
        path = str(raw).strip().lstrip("./")
        if not path:
            continue
        if known:
            prefix = path.rstrip("/") + "/"
            matches = sorted(f for f in known if f == path or f.startswith(prefix))
            if not matches:
                raise ValidationError(f"review path is not in the target manifest: {raw}")
        else:
            if target_root is not None and not (Path(target_root) / path).exists():
                raise ValidationError(f"review path does not resolve under the target root: {raw}")
            matches = [path]
        selected.extend(matches)
    record = {
        "event": "review", "role": role, "paths": sorted(set(selected)),
        "note": note.strip(), "at": utc_now(),
    }
    append_jsonl(Path(root) / REVIEW_FILE, record)
    return record


def reviewed_paths(root) -> set:
    path = Path(root) / REVIEW_FILE
    if not path.exists():
        return set()
    out = set()
    for row in read_jsonl(path):
        out.update(row.get("paths") or [])
    return out


def diff_manifests(old: dict, new: dict) -> dict:
    """Added, removed and changed files between two manifests, by SHA-256."""
    old_files = {n["label"]: n.get("props", {}).get("sha256") for n in old.get("files") or []}
    new_files = {n["label"]: n.get("props", {}).get("sha256") for n in new.get("files") or []}
    added = sorted(set(new_files) - set(old_files))
    removed = sorted(set(old_files) - set(new_files))
    changed = sorted(k for k in set(old_files) & set(new_files) if old_files[k] != new_files[k])
    return {
        "added": added, "removed": removed, "changed": changed,
        "counts": {
            "added": len(added), "removed": len(removed), "changed": len(changed),
            "unchanged": len(set(old_files) & set(new_files)) - len(changed),
        },
    }


def module_coverage(manifest: dict, refs, reviewed=()) -> dict:
    """Per-module file counts, from evidence refs plus explicitly reviewed paths."""
    cited = cited_files(manifest, refs)
    reviewed = set(reviewed)
    modules: dict = {}
    for node in manifest.get("files") or []:
        module = node.get("props", {}).get("module") or "."
        row = modules.setdefault(module, {"files": 0, "cited": 0, "reviewed": 0})
        row["files"] += 1
        if node["label"] in cited:
            row["cited"] += 1
        if node["label"] in reviewed:
            row["reviewed"] += 1
    touched = cited | (reviewed & {node["label"] for node in manifest.get("files") or []})
    return {
        "cited_files": len(cited),
        "reviewed_files": len(reviewed),
        "touched_files": len(touched),
        "modules": dict(sorted(modules.items())),
    }


def cited_files(manifest: dict, refs) -> set:
    """Target files named by evidence refs (``path`` or ``path:line``)."""
    known = {node["label"] for node in manifest.get("files") or []}
    cited = set()
    for ref in refs:
        path = str(ref or "").split(":", 1)[0].strip().lstrip("./")
        if path in known:
            cited.add(path)
    return cited

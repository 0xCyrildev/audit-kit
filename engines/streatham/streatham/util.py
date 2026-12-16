"""Small, dependency-free helpers. Time, hashing, append-only JSONL, text similarity."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "into", "when", "only",
    "allows", "allow", "which", "would", "could", "should", "there", "their",
    "then", "than", "have", "has", "are", "was", "were", "will", "can", "may",
    "not", "but", "its", "via", "any", "one", "two", "use", "using", "used",
    "attack", "attacker", "target", "finding", "claim", "because", "if",
}


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def now_monotonic() -> float:
    return time.monotonic()


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_dir(path: Path) -> Path:
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_json(path: Path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: Path, obj, mode: int = 0o600) -> None:
    path = Path(path)
    ensure_dir(path.parent)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2, sort_keys=True, ensure_ascii=False)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    os.chmod(path, mode)


def append_jsonl(path: Path, record) -> None:
    path = Path(path)
    ensure_dir(path.parent)
    line = canonical_json(record) + "\n"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(line)
        fh.flush()
        os.fsync(fh.fileno())


def read_jsonl(path: Path) -> list:
    path = Path(path)
    if not path.exists():
        return []
    out = []
    with open(path, "r", encoding="utf-8") as fh:
        for no, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{no}: not JSON: {exc}") from exc
    return out


@contextmanager
def file_lock(path: Path):
    """Cross-process append gate. A store with two writers and no lock has two truths."""
    path = Path(path)
    ensure_dir(path.parent)
    with open(path, "a+") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


_WORD = re.compile(r"[a-z0-9_]{3,}")


def tokens(text: str) -> set:
    return {w for w in _WORD.findall((text or "").lower()) if w not in STOPWORDS}


def jaccard(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def normalize_component(component: str) -> str:
    """Stable grouping key for 'structurally similar component' checks.

    `api:/orders/{id}` and `api:/orders/{oid}` are the same component class. This is a
    normalisation, not an inference: callers still print the raw component.
    """
    c = (component or "").strip().lower()
    c = re.sub(r"\{[^}]*\}", "{id}", c)
    c = re.sub(r"/\d+", "/{id}", c)
    c = re.sub(r"[^a-z0-9:{}_./-]+", "_", c)
    return c


def component_class(claim: dict) -> str:
    meta = claim.get("meta") or {}
    return str(meta.get("component_class") or normalize_component(claim.get("target_component", "")))


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def short_hash(text: str, n: int = 10) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n]


def count_words(text: str) -> int:
    return len(tokens(text))


def make_id(node_type, *parts) -> str:
    """Canonical ``<type>:<part1>:<part2>`` identifier for parsed tool output."""
    return ":".join([str(node_type)] + [str(part) for part in parts])

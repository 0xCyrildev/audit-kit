"""Per-item coverage: the coordinator's ledger, never the auditor's claim.

fourfold separates two jobs that a single agent otherwise blurs: the auditor reads and reports
what it actually covered, and the coordinator ticks the list. The tick is a claim about work that
happened, so it needs a dispatch id, a readback that matches the item it names, and a note with a
resolvable citation. An agent cannot tick its own work here because the ledger records the
auditor and the ticker separately and refuses a match.

Deferral is a first-class outcome. A deferred item stays open and is re-batched with a narrower
scope; an item reported as audited but not actually read is the failure this module exists to
make impossible to record quietly.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from . import properties as P
from .errors import ValidationError
from .util import (append_jsonl, jaccard, read_json, read_jsonl, tokens, utc_now,
                   write_json)

VERDICTS = {"audited", "deferred", "skipped"}
MATCH_FLOOR = 0.5
CONTAINMENT_FLOOR = 0.75
MIN_NOTE = 24
DISPATCH_DIR = "dispatches"
INDEX_FILE = "dispatches.jsonl"
COVERAGE_FILE = "coverage.jsonl"


def coverage_path(root) -> Path:
    return Path(root) / COVERAGE_FILE


def dispatch_dir(root) -> Path:
    return Path(root) / DISPATCH_DIR


def index_path(root) -> Path:
    return Path(root) / INDEX_FILE


# --------------------------------------------------------------------------- ledger
def records(root) -> list:
    return read_jsonl(coverage_path(root))


def state(root) -> dict:
    """Latest verdict per item, with its deferral history folded in."""
    out: dict = {}
    for record in records(root):
        item = record.get("item")
        if not item:
            continue
        row = out.setdefault(item, {"deferred": 0, "verdict": None})
        if record.get("verdict") == "deferred":
            row["deferred"] += 1
        row.update({
            "verdict": record.get("verdict"),
            "dispatch": record.get("dispatch"),
            "auditor": record.get("auditor"),
            "by": record.get("by"),
            "note": record.get("note"),
            "evidence": record.get("evidence") or [],
            "at": record.get("at"),
            "reason": record.get("reason"),
        })
    return out


def covered_ids(root) -> set:
    return {item for item, row in state(root).items() if row.get("verdict") == "audited"}


def open_items(root, list_name: str | None = None) -> list:
    current = state(root)
    out = []
    for item in P.load(root):
        if list_name and item.get("list") != list_name:
            continue
        row = current.get(item["id"]) or {}
        if row.get("verdict") in {"audited", "skipped"}:
            continue
        out.append(item)
    return out


def summary(root) -> dict:
    current = state(root)
    items = P.load(root)
    by_list: dict = {}
    for item in items:
        bucket = by_list.setdefault(item["list"], {
            "total": 0, "audited": 0, "deferred": 0, "skipped": 0, "open": 0,
        })
        bucket["total"] += 1
        verdict = (current.get(item["id"]) or {}).get("verdict")
        if verdict == "audited":
            bucket["audited"] += 1
        elif verdict == "skipped":
            bucket["skipped"] += 1
        elif verdict == "deferred":
            bucket["deferred"] += 1
            bucket["open"] += 1
        else:
            bucket["open"] += 1
    total = sum(row["total"] for row in by_list.values())
    audited = sum(row["audited"] for row in by_list.values())
    return {
        "at": utc_now(),
        "by_list": by_list,
        "total": total,
        "audited": audited,
        "open": sum(row["open"] for row in by_list.values()),
        "ratio": round(audited / total, 4) if total else 0.0,
        "statement": P.read_statement(root),
    }


# --------------------------------------------------------------------------- dispatches
def _dispatch_path(root, dispatch_id: str) -> Path:
    return dispatch_dir(root) / f"{dispatch_id}.json"


def create_dispatch(root, role: str, agent: str, batch: list, why: str,
                    task: str = "audit") -> dict:
    """Record a labeled batch before it is launched. Labels are the readback contract."""
    if not batch:
        raise ValidationError("a dispatch needs at least one item")
    if len(batch) > 3:
        raise ValidationError(
            "a batch is one to three items; a longer list gets scanned instead of read"
        )
    known = {item["id"]: item for item in P.load(root)}
    labeled = []
    for index, row in enumerate(batch):
        item = known.get(row["id"])
        if item is None:
            raise ValidationError(f"unknown item in batch: {row['id']}")
        labeled.append({
            "label": chr(ord("A") + index),
            "item": item["id"],
            "list": item["list"],
            "text": item["text"],
            "path": item.get("path"),
            "symbol": item.get("symbol"),
        })
    stamp = utc_now().replace("-", "").replace(":", "")
    dispatch_id = f"D-{stamp}-{uuid.uuid4().hex[:6]}"
    record = {
        "id": dispatch_id,
        "kind": "audit",
        "task": task,
        "role": role,
        "agent": agent,
        "items": labeled,
        "why": " ".join(str(why or "").split()),
        "status": "planned",
        "created_at": utc_now(),
        "events": [{"event": "planned", "at": utc_now()}],
    }
    write_json(_dispatch_path(root, dispatch_id), record)
    append_jsonl(index_path(root), {"id": dispatch_id, "event": "planned", "role": role,
                                    "agent": agent, "items": [row["item"] for row in labeled],
                                    "at": record["created_at"]})
    return record


def get_dispatch(root, dispatch_id: str) -> dict:
    record = read_json(_dispatch_path(root, dispatch_id), None)
    if not isinstance(record, dict):
        raise ValidationError(f"unknown dispatch: {dispatch_id}")
    return record


def annotate_dispatch(root, dispatch_id: str, **fields) -> dict:
    """Add build details (command, prompt hash) without changing the dispatch status."""
    record = get_dispatch(root, dispatch_id)
    record.update(fields)
    write_json(_dispatch_path(root, dispatch_id), record)
    return record


def complete_dispatch(root, dispatch_id: str, **fields) -> dict:
    record = get_dispatch(root, dispatch_id)
    record.update(fields)
    record["status"] = fields.get("status") or ("completed" if fields.get("returncode") == 0
                                                else "failed")
    record.setdefault("events", []).append({"event": record["status"], "at": utc_now()})
    write_json(_dispatch_path(root, dispatch_id), record)
    append_jsonl(index_path(root), {"id": dispatch_id, "event": record["status"],
                                    "at": utc_now()})
    return record


# --------------------------------------------------------------------------- readback
def parse_readback(stdout: str) -> dict | None:
    """The last JSON object in the output that carries a ``readback`` list."""
    decoder = json.JSONDecoder()
    text = stdout or ""
    best = None
    index = 0
    while True:
        start = text.find("{", index)
        if start < 0:
            return best
        try:
            value, end = decoder.raw_decode(text[start:])
        except ValueError:
            index = start + 1
            continue
        if isinstance(value, dict) and isinstance(value.get("readback"), list):
            best = value
        index = start + max(end, 1)


def _match(desc: str, text: str) -> bool:
    if not desc:
        return False
    if jaccard(desc, text) >= MATCH_FLOOR:
        return True
    want, have = tokens(desc), tokens(text)
    if not want or not have:
        return False
    return len(want & have) / min(len(want), len(have)) >= CONTAINMENT_FLOOR


def _ref_problem(ref: str, target_root) -> str | None:
    """Why a citation does not resolve, or None. Mirrors the store's evidence rule."""
    ref = str(ref or "").strip()
    if not ref:
        return "citation is empty"
    if "://" in ref:
        return None
    path_part, _, line_part = ref.partition(":")
    if path_part.startswith("/"):
        return f"citation must be relative to the target root: {ref}"
    path_part = path_part.lstrip("./")
    if not path_part or target_root is None:
        return None
    root = Path(target_root).resolve()
    path = (root / path_part).resolve()
    if root != path and root not in path.parents:
        return f"citation escapes the target root: {ref}"
    if not path.exists():
        return f"citation does not resolve under the target root: {ref}"
    if line_part.isdigit() and path.is_file():
        try:
            lines = sum(1 for _ in path.open("r", encoding="utf-8", errors="replace"))
        except OSError:
            return None
        if int(line_part) > lines:
            return f"citation line is past the end of {path_part}: {ref}"
    return None


def apply_readback(root, dispatch_id: str, readback: dict, target_root=None,
                   by: str = "coordinator") -> dict:
    """Record what the auditor reported. Returns accepted ticks, problems, and findings."""
    dispatch = get_dispatch(root, dispatch_id)
    if dispatch.get("role") == by:
        raise ValidationError("an auditor cannot tick its own batch")
    if not isinstance(readback, dict) or not isinstance(readback.get("readback"), list):
        raise ValidationError("readback must be an object with a 'readback' list")
    labels = {row["label"]: row for row in dispatch.get("items") or []}
    seen: set = set()
    accepted, deferred, skipped, problems = [], [], [], []
    for row in readback["readback"]:
        if not isinstance(row, dict):
            problems.append({"problem": "readback row is not an object", "row": row})
            continue
        label = str(row.get("label") or "").strip().upper()
        assigned = labels.get(label)
        if assigned is None:
            problems.append({"problem": f"label {label!r} was not in this dispatch", "row": row})
            continue
        if label in seen:
            problems.append({"problem": f"label {label} reported twice", "row": row})
            continue
        seen.add(label)
        desc = str(row.get("desc") or "")
        if not _match(desc, assigned["text"]):
            problems.append({
                "problem": "readback description does not match the labeled item",
                "label": label, "expected": assigned["text"], "reported": desc,
            })
            continue
        verdict = str(row.get("verdict") or "").strip().lower()
        if verdict not in VERDICTS:
            problems.append({"problem": f"verdict must be one of {sorted(VERDICTS)}",
                             "label": label, "verdict": verdict})
            continue
        note = " ".join(str(row.get("note") or "").split())
        evidence = row.get("evidence") or []
        if isinstance(evidence, str):
            evidence = [evidence]
        if not isinstance(evidence, list):
            problems.append({"problem": "evidence must be a list of refs", "label": label})
            continue
        ref_problems = [p for p in (_ref_problem(ref, target_root) for ref in evidence) if p]
        if ref_problems:
            problems.append({"problem": "; ".join(ref_problems), "label": label})
            continue
        if verdict == "audited":
            if len(note) < MIN_NOTE:
                problems.append({
                    "problem": f"an audited item needs a substantive note ({MIN_NOTE}+ chars)",
                    "label": label,
                })
                continue
            if not evidence:
                problems.append({
                    "problem": "an audited item needs at least one resolvable citation",
                    "label": label,
                })
                continue
            accepted.append((assigned, note, evidence))
        elif verdict == "deferred":
            reason = " ".join(str(row.get("reason") or "").split())
            if len(reason) < 10:
                problems.append({"problem": "a deferral needs a reason", "label": label})
                continue
            deferred.append((assigned, reason))
        else:
            reason = " ".join(str(row.get("reason") or "").split())
            if len(reason) < 10:
                problems.append({"problem": "a skip needs a reason", "label": label})
                continue
            skipped.append((assigned, reason))

    for assigned, note, evidence in accepted:
        append_jsonl(coverage_path(root), {
            "item": assigned["item"], "list": assigned["list"], "verdict": "audited",
            "dispatch": dispatch_id, "auditor": dispatch.get("role"), "by": by,
            "note": note, "evidence": evidence, "at": utc_now(),
        })
    for assigned, reason in deferred:
        append_jsonl(coverage_path(root), {
            "item": assigned["item"], "list": assigned["list"], "verdict": "deferred",
            "dispatch": dispatch_id, "auditor": dispatch.get("role"), "by": by,
            "reason": reason, "at": utc_now(),
        })
    for assigned, reason in skipped:
        append_jsonl(coverage_path(root), {
            "item": assigned["item"], "list": assigned["list"], "verdict": "skipped",
            "dispatch": dispatch_id, "auditor": dispatch.get("role"), "by": by,
            "reason": reason, "at": utc_now(),
        })

    complete_dispatch(root, dispatch_id, status="reported",
                      reported_at=utc_now(), ticks=[row["item"] for row, _, _ in accepted],
                      deferred=[row["item"] for row, _ in deferred],
                      skipped=[row["item"] for row, _ in skipped],
                      problems=problems)
    return {
        "dispatch": dispatch_id,
        "audited": [{"item": row["item"], "text": row["text"]} for row, _, _ in accepted],
        "deferred": [{"item": row["item"], "text": row["text"], "reason": reason}
                     for row, reason in deferred],
        "skipped": [{"item": row["item"], "text": row["text"], "reason": reason}
                    for row, reason in skipped],
        "problems": problems,
        "findings": readback.get("findings") or [],
        "proposed_items": readback.get("proposed_items") or [],
        "missing": readback.get("missing") or [],
        "out_of_batch": readback.get("out_of_batch") or [],
    }


# --------------------------------------------------------------------------- batching
def _context_key(item: dict) -> str:
    if item["list"] == "code_location":
        path = str(item.get("path") or "")
        # The file's directory, not the repo's first segment: a batch should share the code a
        # single read covers, and `src/routes/a.ts` + `src/routes/b.ts` do while `src/lib/x.ts`
        # does not.
        return path.rsplit("/", 1)[0] if "/" in path else "."
    if item["list"] == "spec_statement":
        return str(item.get("doc") or "")
    return str(item.get("parent") or "root")


def batch(root, limit: int = 3, list_name: str | None = None, why: str = "") -> list:
    """Pick one to three related open items, highest expected severity first.

    The first item is the highest-scoring open item overall (mixing lists is deliberate: each
    list is a different lens, and a finding through one changes what is worth reading next).
    Its companions share its working context, so one careful read serves all of them.
    """
    current = state(root)
    open_rows = open_items(root, list_name)
    if not open_rows:
        return []

    def score(item):
        row = current.get(item["id"]) or {}
        return (int(item.get("risk") or 3) * 10 + int(row.get("deferred") or 0) * 4
                - min(len(item.get("text") or "") // 200, 2))

    open_rows.sort(key=lambda item: (-score(item), item["id"]))
    first = open_rows[0]
    chosen = [first]
    key = _context_key(first)
    for item in open_rows[1:]:
        if len(chosen) >= max(1, min(limit, 3)):
            break
        if item["list"] != first["list"]:
            continue
        if _context_key(item) != key:
            continue
        chosen.append(item)
    return chosen


def batch_preview(root, batch_rows: list) -> list:
    return [{"label": chr(ord("A") + i), **row} for i, row in enumerate(batch_rows)]


# --------------------------------------------------------------------------- verification
def verify(root, target_root=None) -> dict:
    """Audit the coverage ledger itself: every tick must be traceable to a dispatch."""
    items = {item["id"]: item for item in P.load(root)}
    problems = []
    ticks = 0
    for record in records(root):
        item_id = record.get("item")
        if item_id not in items:
            problems.append(f"coverage names unknown item {item_id}")
            continue
        if record.get("by") == record.get("auditor"):
            problems.append(f"{item_id}: ticked by its own auditor ({record.get('by')})")
        if record.get("verdict") == "audited":
            ticks += 1
            if not record.get("dispatch"):
                problems.append(f"{item_id}: audited with no dispatch id")
                continue
            try:
                dispatch = get_dispatch(root, record["dispatch"])
            except ValidationError:
                problems.append(f"{item_id}: dispatch {record['dispatch']} does not exist")
                continue
            assigned = {row["item"]: row for row in dispatch.get("items") or []}
            if item_id not in assigned:
                problems.append(f"{item_id}: dispatch {record['dispatch']} did not label it")
            if not record.get("evidence"):
                problems.append(f"{item_id}: audited with no citation")
            for ref in record.get("evidence") or []:
                problem = _ref_problem(ref, target_root)
                if problem:
                    problems.append(f"{item_id}: {problem}")
        elif record.get("verdict") == "deferred":
            if len(str(record.get("reason") or "")) < 10:
                problems.append(f"{item_id}: deferral without a reason")
    return {
        "items": len(items),
        "coverage_records": len(records(root)),
        "ticks": ticks,
        "problems": problems,
        "ok": not problems,
    }


def render_ledger(root) -> str:
    """A markdown view: what was audited, what was deferred, what is still open."""
    current = state(root)
    items = P.load(root)
    lines = ["# Coverage ledger", ""]
    for list_name in P.LISTS:
        subset = [item for item in items if item["list"] == list_name]
        if not subset:
            continue
        audited = sum(1 for item in subset
                      if (current.get(item["id"]) or {}).get("verdict") == "audited")
        lines += [f"## {list_name.replace('_', ' ').title()}s ({audited}/{len(subset)})", ""]
        for item in subset:
            row = current.get(item["id"]) or {}
            verdict = row.get("verdict") or "open"
            mark = {"audited": "x", "deferred": "~", "skipped": "-"}.get(verdict, " ")
            line = f"- [{mark}] {item['id']}: {item['text']}"
            if verdict == "deferred":
                line += f" _(deferred: {row.get('reason')})_"
            elif verdict == "skipped":
                line += f" _(skipped: {row.get('reason')})_"
            lines.append(line)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"

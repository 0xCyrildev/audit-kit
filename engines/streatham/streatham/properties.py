"""The property tree: what an engagement is auditing for, and the unit of coverage.

fourfold's central observation is that a model finds a bug when the code and the property it
violates share a context window. The property therefore has to exist as an artifact before any
auditing starts: one tight paragraph, decomposed into mechanism-level children an auditor can
argue for or against. This module owns that artifact and the append-only item log underneath it.

Two rules are mechanical here rather than stylistic:

* the paragraph is a security property, not a bug list. A file path or line number in it is
  refused, because a property that names one bug cannot scope the next one.
* every item is append-only and deduplicated on its content, so re-running an enumerator can
  only add. If any agent could rewrite the list, the audit's history would stop being a record.
"""

from __future__ import annotations

import re
from pathlib import Path

from .errors import ValidationError
from .util import append_jsonl, ensure_dir, jaccard, read_jsonl, sha256_text, tokens, utc_now

LISTS = ("property", "failure_mode", "code_location", "spec_statement")
PREFIX = {"property": "P", "failure_mode": "FM", "code_location": "CL",
          "spec_statement": "SS"}

# fourfold's granularity floors, expressed as checks a program can make. A property and a
# failure mode are pattern/mechanism level; an item that names one file and line is a bug
# hypothesis, which belongs in an auditor's output, not in the list it was dispatched from.
MAX_WORDS = {"property": 45, "failure_mode": 45}
# (content tokens, raw words): the smallest honest shape for each floor.
MIN_WORDS = {"property": (3, 4), "failure_mode": (2, 2)}

FILE_LINE_RE = re.compile(
    r"(?:[\w.-]+/)+[\w.-]+\.(?:ts|tsx|js|jsx|mjs|cjs|py|rs|sol|move|go|java|rb|php|sh|yml|yaml)"
    r":\d+"
)
BARE_FILE_RE = re.compile(
    r"[\w.-]+\.(?:ts|tsx|js|jsx|py|rs|sol|move|go|java|rb|php):\d+"
)
SPEC_MIN_QUOTE = 12
SPEC_MAX_QUOTE = 1200

STATEMENT_FILE = "property.md"
ITEMS_FILE = "items.jsonl"


# --------------------------------------------------------------------------- statement
def statement_path(root) -> Path:
    return Path(root) / STATEMENT_FILE


def read_statement(root) -> str:
    """The property paragraph, or "" when the engagement has not written one."""
    path = statement_path(root)
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8")
    body = []
    started = False
    for line in text.splitlines():
        if line.startswith("# ") and not started:
            started = True
            continue
        if started and line.startswith("## "):
            break
        if started:
            body.append(line)
    return " ".join(" ".join(body).split())


def write_statement(root, paragraph: str, out_of_scope=None, replace: bool = False) -> dict:
    """Write the scope paragraph. Refuses a paragraph that is itself a bug hypothesis."""
    text = " ".join((paragraph or "").split())
    words = tokens(text)
    if len(words) < 12:
        raise ValidationError(
            "a property paragraph needs at least twelve content words; a one-line property "
            "scopes nothing and every downstream item inherits the vagueness"
        )
    if len(text) > 1400:
        raise ValidationError("a property paragraph must fit in 1400 characters")
    if FILE_LINE_RE.search(text) or BARE_FILE_RE.search(text):
        raise ValidationError(
            "a property must not name a file and line: that is a bug hypothesis, and it cannot "
            "scope the bugs nobody has thought of yet"
        )
    path = statement_path(root)
    if path.exists() and not replace:
        raise ValidationError(
            f"{path} already exists; the property is the audit's scope boundary. Pass "
            "--replace only if you mean to re-scope the whole engagement"
        )
    excluded = [str(x).strip() for x in (out_of_scope or []) if str(x).strip()]
    body = [f"# Security property", "", text, ""]
    if excluded:
        body += ["## Out of scope", ""] + [f"- {item}" for item in excluded] + [""]
    ensure_dir(path.parent)
    path.write_text("\n".join(body), encoding="utf-8")
    return {"path": str(path), "sha256": sha256_text(text), "words": len(words),
            "out_of_scope": excluded}


def statement_digest(root) -> str:
    return sha256_text(read_statement(root))


# --------------------------------------------------------------------------- items
def items_path(root) -> Path:
    return Path(root) / ITEMS_FILE


def load(root) -> list:
    return read_jsonl(items_path(root))


def by_id(root) -> dict:
    return {item["id"]: item for item in load(root)}


def _next_id(records, list_name: str, width: int = 4) -> str:
    prefix = PREFIX[list_name]
    top = 0
    for record in records:
        rid = str(record.get("id", ""))
        if rid.startswith(prefix + "-"):
            try:
                top = max(top, int(rid.split("-", 1)[1]))
            except ValueError:
                continue
    return f"{prefix}-{top + 1:0{width}d}"


def _floor_problem(list_name: str, text: str, path, symbol, quote) -> str | None:
    words = tokens(text)
    raw_words = re.findall(r"[A-Za-z0-9_]{3,}", text or "")
    if list_name in MAX_WORDS:
        # A label ("auth") is not an item. Two content words plus three real words is the
        # smallest honest floor: "MEV sandwich attack" passes, "rate limit" does not.
        content_min, word_min = MIN_WORDS[list_name]
        if len(words) < content_min or len(raw_words) < word_min:
            return f"{list_name} item needs a real description, not a label"
        if len(text.split()) > MAX_WORDS[list_name]:
            return (f"{list_name} item is {len(text.split())} words; the floor is mechanism/"
                    f"pattern level (<= {MAX_WORDS[list_name]}), not a paragraph")
        if FILE_LINE_RE.search(text) or BARE_FILE_RE.search(text):
            return ("item names a file and line: that is an instance-level bug hypothesis. "
                    "Name the mechanism or pattern; the auditor finds instances")
    if list_name == "code_location":
        if not path:
            return "a code_location item needs a path relative to the target root"
        if not text or len(words) < 2:
            return "a code_location item needs a description of what is relevant there"
    if list_name == "spec_statement":
        if not quote or not str(quote).strip():
            return "a spec_statement item needs the quoted normative statement"
        qlen = len(str(quote).strip())
        if qlen < SPEC_MIN_QUOTE:
            return f"quoted statement is shorter than {SPEC_MIN_QUOTE} characters"
        if qlen > SPEC_MAX_QUOTE:
            return f"quoted statement is longer than {SPEC_MAX_QUOTE} characters; quote the rule"
    return None


def _resolve_target(target_root, rel: str) -> Path:
    root = Path(target_root).resolve()
    candidate = (root / rel).resolve()
    if root != candidate and root not in candidate.parents:
        raise ValidationError(f"path escapes the target root: {rel}")
    return candidate


def _dedupe_key(list_name: str, text: str, path=None, symbol=None, doc=None,
                line=None) -> str:
    parts = [list_name, " ".join(sorted(tokens(text)))]
    if list_name == "code_location":
        # The same sentence at two sites is two units of work. Without the location in the key
        # a sweep of a repeated construct collapses to one item and the rest go unread.
        parts += [str(path or ""), str(symbol or ""), str(line or "")]
    elif list_name == "spec_statement":
        parts.append(str(doc or ""))
    return sha256_text("\x00".join(parts))


def _duplicate(records, list_name: str, text: str, path=None, symbol=None,
               doc=None, line=None) -> dict | None:
    key = _dedupe_key(list_name, text, path, symbol, doc, line)
    for record in records:
        if record.get("list") != list_name:
            continue
        if record.get("dedupe") == key:
            return record
        if list_name in {"code_location", "spec_statement"}:
            # A near-identical description of a different location is not a duplicate.
            if (record.get("path"), record.get("symbol"), record.get("doc"),
                    record.get("line")) != (path, symbol, doc, line):
                continue
        if jaccard(record.get("text", ""), text) >= 0.9:
            return record
    return None


def append(root, item: dict, target_root=None) -> dict:
    """Validate and append one item. Returns the stored record.

    ``item`` keys: ``list``, ``text``, optional ``parent``, ``path``, ``line``, ``symbol``,
    ``quote``, ``doc``, ``risk`` (1-5), ``source``, ``attack_class``.
    """
    if not isinstance(item, dict):
        raise ValidationError("item must be an object")
    list_name = str(item.get("list") or "")
    if list_name not in LISTS:
        raise ValidationError(f"list must be one of {LISTS}")
    text = " ".join(str(item.get("text") or "").split())
    if not text:
        raise ValidationError("item.text is required")
    path = item.get("path")
    symbol = item.get("symbol")
    quote = item.get("quote")
    problem = _floor_problem(list_name, text, path, symbol, quote)
    if problem:
        raise ValidationError(problem)

    records = load(root)
    parent = item.get("parent")
    if parent:
        parents = {r["id"]: r for r in records}
        if parent not in parents:
            raise ValidationError(f"parent {parent} does not exist")
        if parents[parent].get("list") != list_name:
            raise ValidationError(
                f"parent {parent} is a {parents[parent].get('list')} item, not a {list_name} item"
            )
    line = item.get("line")
    if line is not None:
        try:
            line = int(line)
        except (TypeError, ValueError):
            raise ValidationError("line must be a positive integer") from None
        if line < 1:
            raise ValidationError("line must be a positive integer")

    duplicate = _duplicate(records, list_name, text, path, symbol, item.get("doc"), line)
    if duplicate is not None:
        return {**duplicate, "duplicate": True}

    if list_name == "code_location":
        if target_root is None:
            raise ValidationError(
                "code_location items need a target root so the path can be checked"
            )
        resolved = _resolve_target(target_root, str(path))
        if not resolved.is_file():
            raise ValidationError(f"code_location path does not resolve: {path}")
        body = resolved.read_text(encoding="utf-8", errors="replace")
        if symbol and not re.search(r"\b" + re.escape(str(symbol)) + r"\b", body):
            raise ValidationError(
                f"symbol {symbol!r} does not occur in {path}; the item would send an "
                "auditor to a function that is not there"
            )
        if line is not None and line > len(body.splitlines()):
            raise ValidationError(
                f"line {line} is past the end of {path}; a code location must point at code"
            )
    if list_name == "spec_statement":
        doc = item.get("doc")
        if doc and target_root is not None:
            doc_path = _resolve_target(target_root, str(doc))
            if doc_path.is_file():
                body = " ".join(doc_path.read_text(encoding="utf-8", errors="replace").split())
                if " ".join(str(quote).split()) not in body:
                    raise ValidationError(
                        f"the quoted statement does not occur verbatim in {doc}; a spec "
                        "statement is quoted, never paraphrased"
                    )

    risk = item.get("risk", 3)
    try:
        risk = int(risk)
    except (TypeError, ValueError):
        raise ValidationError("risk must be an integer from 1 to 5") from None
    if risk < 1 or risk > 5:
        raise ValidationError("risk must be an integer from 1 to 5")

    record = {
        "id": _next_id(records, list_name),
        "list": list_name,
        "text": text,
        "parent": parent,
        "path": path,
        "symbol": symbol,
        "quote": " ".join(str(quote).split()) if quote else None,
        "doc": item.get("doc"),
        "line": line,
        "attack_class": item.get("attack_class"),
        "risk": risk,
        "source": item.get("source") or "manual",
        "dedupe": _dedupe_key(list_name, text, path, symbol, item.get("doc"), line),
        "created_at": utc_now(),
    }
    append_jsonl(items_path(root), record)
    return record


def append_many(root, items, target_root=None) -> dict:
    stored, duplicates, refused = [], [], []
    for item in items:
        try:
            record = append(root, item, target_root=target_root)
        except ValidationError as exc:
            refused.append({"item": item, "problem": str(exc)})
            continue
        if record.get("duplicate"):
            duplicates.append(record["id"])
        else:
            stored.append(record)
    return {"stored": stored, "duplicates": duplicates, "refused": refused}


# --------------------------------------------------------------------------- tree
def children(records, parent=None) -> list:
    return [r for r in records if (r.get("parent") or None) == parent]


def tree(records) -> list:
    roots = children(records, None)
    out = []
    for root in roots:
        node = dict(root)
        node["children"] = tree_of(records, root["id"])
        out.append(node)
    return out


def tree_of(records, parent_id) -> list:
    out = []
    for child in children(records, parent_id):
        node = dict(child)
        node["children"] = tree_of(records, child["id"])
        out.append(node)
    return out


def render(records, state=None, statement: str = "") -> str:
    """Markdown checkbox tree. Ticked only where the coverage ledger says audited."""
    state = state or {}
    lines = []
    if statement:
        lines += ["# Security property", "", statement, ""]
    def walk(nodes, depth):
        for node in nodes:
            verdict = (state.get(node["id"]) or {}).get("verdict")
            box = "x" if verdict == "audited" else " "
            pad = "  " * depth
            lines.append(f"{pad}- [{box}] {node['id']}: {node['text']}")
            walk(node.get("children") or [], depth + 1)
    for list_name in LISTS:
        subset = [r for r in records if r.get("list") == list_name]
        if not subset:
            continue
        lines += [f"## {list_name.replace('_', ' ').title()}s", ""]
        walk(tree(subset), 0)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def anchor_problem(root, item_id) -> str | None:
    """Why ``item_id`` is not a usable anchor, or None when it is."""
    if not item_id:
        return "no property anchor: every finding must name the property it violates"
    record = by_id(root).get(str(item_id))
    if record is None:
        return f"property anchor {item_id} does not exist in this engagement"
    if record.get("list") != "property":
        return f"anchor {item_id} is a {record.get('list')} item, not a property"
    return None

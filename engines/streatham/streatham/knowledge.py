"""Vendored security knowledge: checklists, attack vectors, references and a tool catalog.

The corpus is data. Nothing here executes a tool or promotes an item to a finding. It exists so a
brief can carry a small, role-relevant slice of a much larger methodology, and so the report can be
honest about which selected items a claim actually touched.

Provenance and licences are in `knowledge/ATTRIBUTION.md`. Every source file is hashed at load time;
the digest is recorded at preflight, so a report can state which corpus it used.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ValidationError
from .util import sha256_bytes, tokens, utc_now

CHECKLIST_FILE_RE = re.compile(r"^(\d{2})-[a-z0-9-]+\.md$")
BULLET_ITEM_RE = re.compile(
    r"^\s*[-*]\s*\[[ xX]?\]\s*\*\*([A-Z]{2,4}-\d{3})\*\*\s*:?\s*(.*)$"
)
TABLE_ITEM_RE = re.compile(
    r"^\|\s*([A-Z]{2,4}-\d{3})\s*\|\s*(.*?)\s*\|\s*(\d+)\s*\|\s*$"
)
VECTOR_FILE_RE = re.compile(r"^(\d{3})-[a-z0-9-]+\.md$")
INDEX_ROW_RE = re.compile(r"^\|\s*(\d{1,3})\s*\|\s*\[[^\]]*\]\([^)]*\)\s*\|\s*(\d+)\s*\|\s*(.*?)\s*\|\s*$")
WORD_RE = re.compile(r"[a-z0-9]+")

# Which checklist families a role's domain should see. Rust is Solana-heavy in this corpus, so the
# on-chain checklists are included only for rust roles; EVM/Move get the universal and language items.
DOMAIN_CHECKLISTS = {
    "web2": ("08", "09", "10", "11", "12", "13", "14", "15", "16", "17", "18"),
    "evm": ("11", "12", "13", "15", "16", "18"),
    "move": ("11", "12", "13", "15", "16", "18"),
    "rust": ("01", "02", "03", "04", "05", "06", "07", "20", "11", "12", "13", "16", "18"),
    "cross": ("11", "12", "13", "16", "18"),
}

# Checklist families that only make sense for one language. When the target's languages are
# known (from the surface manifest), a family for an absent language is not offered.
LANGUAGE_CHECKLISTS = {
    "01": "rust", "02": "rust", "03": "rust", "04": "rust", "05": "rust", "06": "rust",
    "07": "rust", "20": "rust",
    "08": "typescript",
    "14": "python",
}

DOMAIN_TOOL_CATEGORIES = {
    "web2": ("recon", "web", "vuln"),
    "rust": ("vuln", "recon"),
    "evm": ("vuln",),
    "move": ("vuln",),
    "cross": ("recon", "vuln"),
}

# When no vector maps onto a role's attack classes, fall back to the vector categories a
# discipline can plausibly reason about. This is deliberately broad: a vector is a prompt.
FALLBACK_VECTOR_CATEGORIES = {
    "web2": {"backend", "frontend", "devops", "ai-agent"},
    "rust": {"crypto", "backend", "dos", "ai-agent"},
    "evm": {"crypto", "dos", "ai-agent"},
    "move": {"crypto", "dos", "ai-agent"},
    "cross": {"crypto", "backend", "frontend", "devops", "ai-agent", "dos"},
}

# Vectors are mapped onto Streatham's controlled attack vocabulary. A vector may inform more than one
# class; the mapping is intentionally curated rather than inferred from a model.
VECTOR_CLASSES = {
    1: ("secrets_exposure",),
    2: ("flash_loan", "oracle_manipulation", "price_manipulation"),
    3: ("reentrancy",),
    4: ("access_control", "privilege_escalation"),
    5: ("oracle_manipulation",),
    6: ("price_manipulation", "business_logic"),
    7: ("race_condition", "price_manipulation"),
    8: ("access_control", "governance"),
    9: ("account_confusion", "delegatecall"),
    10: ("account_confusion",),
    11: ("arithmetic",),
    12: ("arithmetic",),
    13: ("missing_signer",),
    14: ("account_confusion",),
    15: ("ownership_validation",),
    16: ("account_confusion",),
    17: ("business_logic", "price_manipulation"),
    18: ("fee_extraction",),
    19: ("dos",),
    20: ("proxy_storage", "access_control"),
    21: ("governance",),
    22: ("signature", "replay"),
    23: ("account_confusion", "fee_extraction"),
    24: ("account_confusion",),
    25: ("resource_exhaustion",),
    26: ("account_confusion",),
    27: ("account_confusion",),
    28: ("race_condition",),
    29: ("race_condition",),
    30: ("governance", "access_control"),
    31: ("injection_nosql",),
    32: ("injection_sql",),
    33: ("mass_assignment",),
    34: ("authz_bfla", "privilege_escalation"),
    35: ("authn_jwt",),
    36: ("ssrf",),
    37: ("storage_misconfig", "info_leak"),
    38: ("authz_idor",),
    39: ("rate_limit",),
    40: ("injection_command",),
    41: ("path_traversal",),
    42: ("deserialization",),
    43: ("prototype_pollution",),
    44: ("injection_template",),
    45: ("signature",),
    46: ("graphql",),
    47: ("csrf",),
    48: ("dos",),
    49: ("info_leak",),
    50: ("authn_session",),
    51: ("info_leak",),
    52: ("dos",),
    53: ("signature",),
    54: ("authn_session", "access_control"),
    55: ("info_leak",),
    56: ("xss",),
    57: ("xss",),
    58: ("xss",),
    59: ("csrf",),
    60: ("csrf",),
    61: ("info_leak",),
    62: ("authz_bfla",),
    63: ("postmessage",),
    64: ("secrets_exposure",),
    65: ("info_leak",),
    66: ("info_leak",),
    67: ("signature",),
    68: ("supply_chain",),
    69: ("supply_chain",),
    70: ("ssrf", "info_leak"),
    71: ("storage_misconfig",),
    72: ("secrets_exposure",),
    73: ("supply_chain", "storage_misconfig"),
    74: ("info_leak",),
    75: ("info_leak",),
    76: ("supply_chain",),
    77: ("supply_chain",),
    78: ("secrets_exposure",),
    79: ("secrets_exposure",),
    80: ("supply_chain",),
    81: ("storage_misconfig",),
    82: ("info_leak",),
    83: ("rate_limit",),
    84: ("prototype_pollution",),
    85: ("ssrf",),
    86: ("deserialization",),
    87: ("info_leak",),
    88: ("storage_misconfig",),
    89: ("supply_chain",),
    90: ("storage_misconfig",),
    91: ("access_control",),
    92: ("storage_misconfig",),
    93: ("info_leak",),
    94: ("dos",),
    95: ("weak_randomness",),
    96: ("storage_misconfig",),
    97: ("secrets_exposure",),
    98: ("authz_bfla",),
    99: ("csrf",),
    100: ("storage_misconfig",),
    101: ("account_confusion",),
    102: ("signature",),
    103: ("account_confusion",),
    104: ("account_confusion",),
    105: ("account_confusion", "fee_extraction"),
    106: ("account_confusion",),
    107: ("account_confusion",),
    108: ("account_confusion",),
    109: ("account_confusion",),
    110: ("secrets_exposure", "access_control"),
    111: ("resource_exhaustion",),
    112: ("secrets_exposure",),
    113: ("signature",),
    114: ("supply_chain", "access_control"),
    115: ("injection_command",),
    116: ("supply_chain", "access_control"),
    117: ("access_control",),
    118: ("access_control",),
    119: ("replay",),
    120: ("weak_randomness",),
    121: ("account_confusion",),
    122: ("info_leak",),
    123: ("resource_exhaustion",),
    124: ("secrets_exposure",),
    125: ("price_manipulation",),
    126: ("authn_session", "access_control"),
    127: ("resource_exhaustion",),
    128: ("arithmetic",),
    129: ("race_condition",),
    130: ("arithmetic", "price_manipulation"),
    131: ("resource_exhaustion",),
}

CATEGORY_CLASSES = {
    "crypto": ("access_control", "account_confusion", "arithmetic", "reentrancy",
               "oracle_manipulation", "missing_signer", "ownership_validation"),
    "backend": ("authz_idor", "authz_bfla", "authn_session", "authn_jwt", "injection_sql",
                "injection_nosql", "injection_command", "ssrf", "xss", "csrf", "graphql",
                "mass_assignment", "rate_limit", "path_traversal", "deserialization"),
    "frontend": ("xss", "csrf", "postmessage", "prototype_pollution", "secrets_exposure",
                 "info_leak", "supply_chain"),
    "devops": ("supply_chain", "secrets_exposure", "storage_misconfig", "info_leak",
               "rate_limit", "weak_randomness", "deserialization", "ssrf"),
    "ai-agent": ("secrets_exposure", "access_control", "supply_chain", "injection_command"),
    "dos": ("dos", "resource_exhaustion"),
}


@dataclass(frozen=True)
class ChecklistItem:
    id: str
    checklist: str
    checklist_title: str
    section: str
    text: str
    severity: int

    def to_dict(self) -> dict:
        return {
            "id": self.id, "checklist": self.checklist,
            "checklist_title": self.checklist_title, "section": self.section,
            "text": self.text, "severity": self.severity,
        }


@dataclass(frozen=True)
class Vector:
    id: int
    title: str
    severity: int
    category: str
    text: str
    markers: str = ""
    attack_classes: tuple = ()

    def to_dict(self) -> dict:
        return {
            "id": self.id, "title": self.title, "severity": self.severity,
            "category": self.category, "markers": self.markers,
            "attack_classes": list(self.attack_classes),
        }


@dataclass(frozen=True)
class Reference:
    path: str
    title: str

    def to_dict(self) -> dict:
        return {"path": self.path, "title": self.title}


@dataclass(frozen=True)
class Tool:
    name: str
    category: str
    binary: str
    invocation: str
    output_format: str
    safe: bool
    produces: tuple = ()

    def to_dict(self) -> dict:
        return {
            "name": self.name, "category": self.category, "binary": self.binary,
            "invocation": self.invocation, "output_format": self.output_format,
            "safe": self.safe, "produces": list(self.produces),
        }


def _frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta = {}
    for line in parts[1].strip().splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta, parts[2]


def _title_of(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


class KnowledgeBase:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.items: dict[str, ChecklistItem] = {}
        self.checklists: dict[str, str] = {}
        self.vectors: dict[int, Vector] = {}
        self.references: list[Reference] = []
        self.tools: list[Tool] = []
        self._hasher = None
        self._load()

    # ------------------------------------------------------------------ loading
    def _digest_path(self, path: Path) -> None:
        rel = path.relative_to(self.root).as_posix()
        self._hasher.update(rel.encode("utf-8"))
        self._hasher.update(b"\0")
        self._hasher.update(path.read_bytes())
        self._hasher.update(b"\0")

    def _load(self) -> None:
        import hashlib

        self._hasher = hashlib.sha256()
        auditor = self.root / "auditor"
        checklist_dir = auditor / "checklists"
        if checklist_dir.exists():
            for path in sorted(checklist_dir.glob("*.md")):
                match = CHECKLIST_FILE_RE.match(path.name)
                if not match:
                    continue
                number = match.group(1)
                self._digest_path(path)
                self._load_checklist(number, path)
        vector_dir = auditor / "known-vectors"
        if vector_dir.exists():
            markers = self._load_index_markers(vector_dir / "INDEX.md")
            for path in sorted(vector_dir.glob("*.md")):
                if path.name == "INDEX.md" or not VECTOR_FILE_RE.match(path.name):
                    continue
                self._digest_path(path)
                self._load_vector(path, markers)
        for sub in ("references", "templates", "discovery", "docs"):
            base = auditor / sub
            if not base.exists():
                continue
            for path in sorted(base.rglob("*.md")):
                self._digest_path(path)
                text = path.read_text(encoding="utf-8", errors="replace")
                self.references.append(Reference(
                    path=path.relative_to(self.root).as_posix(),
                    title=_title_of(text, path.stem.replace("-", " ")),
                ))
        methods = self.root / "methods"
        if methods.exists():
            for path in sorted(methods.rglob("*.md")):
                self._digest_path(path)
                text = path.read_text(encoding="utf-8", errors="replace")
                self.references.append(Reference(
                    path=path.relative_to(self.root).as_posix(),
                    title=_title_of(text, path.stem.replace("-", " ")),
                ))
        guide = self.root / "fp-guide.md"
        if guide.exists():
            # The false-positive guide is referenced by every batch prompt, so its text is part
            # of the corpus digest: changing the discipline changes what the report can claim.
            self._digest_path(guide)
            self.references.append(Reference(
                path="fp-guide.md", title=_title_of(guide.read_text(encoding="utf-8"),
                                                    "false-positive discipline"),
            ))
        tools_path = self.root / "tools.json"
        if tools_path.exists():
            self._digest_path(tools_path)
            self._load_tools(tools_path)
        self.digest = self._hasher.hexdigest()

    def _load_checklist(self, number: str, path: Path) -> None:
        text = path.read_text(encoding="utf-8", errors="replace")
        title = _title_of(text, path.stem)
        self.checklists[number] = title
        section = ""
        for line in text.splitlines():
            if line.startswith("## "):
                section = line[3:].strip()
                continue
            match = BULLET_ITEM_RE.match(line)
            severity = 5
            if match:
                item_id, body = match.group(1), match.group(2).strip()
            else:
                match = TABLE_ITEM_RE.match(line)
                if not match:
                    continue
                item_id, body = match.group(1), match.group(2).strip()
                severity = int(match.group(3))
            # A table row can repeat an ID in a later cross-reference; keep the first item.
            if item_id in self.items:
                continue
            self.items[item_id] = ChecklistItem(
                id=item_id, checklist=number, checklist_title=title,
                section=section, text=body, severity=max(1, min(10, severity)),
            )

    @staticmethod
    def _load_index_markers(path: Path) -> dict[int, str]:
        out = {}
        if not path.exists():
            return out
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            match = INDEX_ROW_RE.match(line)
            if match:
                out[int(match.group(1))] = match.group(3).strip()
        return out

    def _load_vector(self, path: Path, markers: dict[int, str]) -> None:
        text = path.read_text(encoding="utf-8", errors="replace")
        meta, body = _frontmatter(text)
        try:
            vector_id = int(meta.get("id") or 0)
        except ValueError:
            return
        if vector_id <= 0 or vector_id in self.vectors:
            return
        category = str(meta.get("category") or "other")
        classes = VECTOR_CLASSES.get(vector_id)
        if not classes:
            classes = CATEGORY_CLASSES.get(category, ())
        self.vectors[vector_id] = Vector(
            id=vector_id,
            title=str(meta.get("title") or f"Vector {vector_id}"),
            severity=max(1, min(10, int(meta.get("severity") or 5))),
            category=category,
            text=body,
            markers=markers.get(vector_id, ""),
            attack_classes=tuple(classes),
        )

    def _load_tools(self, path: Path) -> None:
        import json

        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data.get("tools") if isinstance(data, dict) else data
        for row in rows or []:
            if not isinstance(row, dict) or not row.get("name"):
                continue
            self.tools.append(Tool(
                name=str(row["name"]),
                category=str(row.get("category") or "other"),
                binary=str(row.get("binary") or row["name"]),
                invocation=str(row.get("invocation") or ""),
                output_format=str(row.get("output_format") or ""),
                safe=bool(row.get("safe", False)),
                produces=tuple(row.get("produces") or ()),
            ))
        self.tools.sort(key=lambda t: (t.category, t.name))

    # ------------------------------------------------------------------ queries
    def item(self, item_id: str) -> ChecklistItem:
        try:
            return self.items[item_id]
        except KeyError:
            raise ValidationError(f"unknown checklist item: {item_id}") from None

    def vector(self, vector_id: int) -> Vector:
        try:
            return self.vectors[int(vector_id)]
        except (KeyError, ValueError):
            raise ValidationError(f"unknown attack vector: {vector_id}") from None

    def counts(self) -> dict:
        return {
            "checklists": len(self.checklists),
            "checklist_items": len(self.items),
            "vectors": len(self.vectors),
            "references": len(self.references),
            "tools": len(self.tools),
        }

    def snapshot(self) -> dict:
        return {
            "corpus_sha256": self.digest,
            "counts": self.counts(),
            "checklists": dict(sorted(self.checklists.items())),
        }

    def validate_refs(self, claim: dict) -> None:
        items = claim.get("checklist_items")
        if items is not None:
            if not isinstance(items, list) or len(items) > 50:
                raise ValidationError("checklist_items must be a list of at most 50 ids")
            unknown = [i for i in items if not isinstance(i, str) or i not in self.items]
            if unknown:
                raise ValidationError(f"unknown checklist item(s): {unknown[:5]}")
        vectors = claim.get("vectors")
        if vectors is not None:
            if not isinstance(vectors, list) or len(vectors) > 50:
                raise ValidationError("vectors must be a list of at most 50 ids")
            unknown = []
            for v in vectors:
                try:
                    if int(v) not in self.vectors:
                        unknown.append(v)
                except (TypeError, ValueError):
                    unknown.append(v)
            if unknown:
                raise ValidationError(f"unknown attack vector(s): {unknown[:5]}")

    # ------------------------------------------------------------------ selection
    @staticmethod
    def _role_terms(role) -> set:
        raw = role.raw
        text = " ".join([
            role.id.replace(".", " "),
            str(raw.get("name") or ""),
            str(raw.get("mandate") or ""),
            " ".join(raw.get("attack_classes") or []),
            " ".join(raw.get("techniques") or []),
            " ".join(raw.get("challenge_domains") or []),
        ])
        return {w for w in WORD_RE.findall(text.lower()) if len(w) > 2}

    def checklist_items_for_role(self, role, limit: int = 12, languages=None) -> list:
        allowed = set(DOMAIN_CHECKLISTS.get(role.domain, ()))
        if languages is not None:
            present = {str(lang).lower() for lang in languages}
            allowed = {
                number for number in allowed
                if LANGUAGE_CHECKLISTS.get(number) is None
                or LANGUAGE_CHECKLISTS[number] in present
            }
        role_terms = self._role_terms(role)
        scored = []
        for item in self.items.values():
            if item.checklist not in allowed:
                continue
            item_terms = set(WORD_RE.findall((item.text + " " + item.section).lower()))
            overlap = len(role_terms & item_terms)
            score = overlap * 3 + item.severity * 0.25
            scored.append((score, item.severity, item.id, item))
        scored.sort(key=lambda row: (-row[0], -row[1], row[2]))
        selected = []
        per_checklist = {}
        for score, severity, item_id, item in scored:
            if per_checklist.get(item.checklist, 0) >= 3:
                continue
            selected.append(item)
            per_checklist[item.checklist] = per_checklist.get(item.checklist, 0) + 1
            if len(selected) >= limit:
                break
        return selected

    def vectors_for_role(self, role, limit: int = 6) -> list:
        role_classes = role.attack_classes
        if "*" in role_classes:
            return sorted(self.vectors.values(), key=lambda v: (-v.severity, v.id))[:limit]
        matched = [v for v in self.vectors.values() if set(v.attack_classes) & role_classes]
        if not matched:
            allowed_categories = FALLBACK_VECTOR_CATEGORIES.get(role.domain, set())
            matched = [v for v in self.vectors.values() if v.category in allowed_categories]
        matched.sort(key=lambda v: (-v.severity, v.id))
        selected = []
        per_category = {}
        for vector in matched:
            if per_category.get(vector.category, 0) >= 2:
                continue
            selected.append(vector)
            per_category[vector.category] = per_category.get(vector.category, 0) + 1
            if len(selected) >= limit:
                break
        return selected

    def references_for_role(self, role, limit: int = 3) -> list:
        role_terms = self._role_terms(role)
        scored = []
        for ref in self.references:
            hay = (ref.title + " " + ref.path).lower()
            overlap = len(role_terms & set(WORD_RE.findall(hay)))
            if overlap:
                scored.append((overlap, ref.path, ref))
        scored.sort(key=lambda row: (-row[0], row[1]))
        out, seen = [], set()
        for _score, _path, ref in scored:
            key = ref.title.lower()
            if key in seen:
                continue
            seen.add(key)
            out.append(ref)
            if len(out) >= limit:
                break
        return out

    def tools_for_role(self, role, limit: int = 5, include_intrusive: bool = False) -> list:
        """One tool per category per round, so a slice is not all recon.

        The catalog is advisory: these entries are never executed by the harness.
        """
        categories = list(DOMAIN_TOOL_CATEGORIES.get(role.domain, ()))
        allowed = set(categories)
        buckets: dict = {}
        for tool in self.tools:
            if allowed and tool.category not in allowed:
                continue
            if not include_intrusive and not tool.safe:
                continue
            buckets.setdefault(tool.category, []).append(tool)
        order = [c for c in categories if c in buckets]
        order += [c for c in sorted(buckets) if c not in order]
        selected = []
        while len(selected) < limit and any(buckets[c] for c in order):
            for category in order:
                if not buckets[category]:
                    continue
                selected.append(buckets[category].pop(0))
                if len(selected) >= limit:
                    break
        return selected

    def knowledge_for_role(self, role, limit_items: int = 12, limit_vectors: int = 6,
                           include_intrusive_tools: bool = False, languages=None) -> dict:
        return {
            "corpus_sha256": self.digest,
            "checklist_items": [
                item.to_dict()
                for item in self.checklist_items_for_role(role, limit_items, languages)
            ],
            "vectors": [
                vector.to_dict() for vector in self.vectors_for_role(role, limit_vectors)
            ],
            "tools": [
                tool.to_dict() for tool in self.tools_for_role(
                    role, include_intrusive=include_intrusive_tools
                )
            ],
            "references": [ref.to_dict() for ref in self.references_for_role(role)],
            "cite_as": {
                "checklist_items": "claim.checklist_items = ['BE-077', ...]",
                "vectors": "claim.vectors = [38, ...]",
            },
            "note": (
                "Selected from the vendored corpus. A checklist item or vector is an investigation "
                "prompt, not a finding; cite the ones you actually checked. Tool entries are "
                "advisory and are never executed by this harness."
            ),
        }

    def search(self, query: str, kind: str = "all", limit: int = 20) -> list:
        terms = set(WORD_RE.findall((query or "").lower()))
        if not terms:
            return []
        rows = []
        if kind in {"all", "checklist", "item"}:
            for item in self.items.values():
                hay = (item.id + " " + item.text + " " + item.section).lower()
                score = len(terms & set(WORD_RE.findall(hay)))
                if score:
                    rows.append((score, "checklist", item.to_dict()))
        if kind in {"all", "vector"}:
            for vector in self.vectors.values():
                hay = (f"{vector.id} {vector.title} {vector.text} {vector.category}").lower()
                score = len(terms & set(WORD_RE.findall(hay)))
                if score:
                    rows.append((score, "vector", vector.to_dict()))
        if kind in {"all", "tool"}:
            for tool in self.tools:
                hay = f"{tool.name} {tool.category} {tool.invocation}".lower()
                score = len(terms & set(WORD_RE.findall(hay)))
                if score:
                    rows.append((score, "tool", tool.to_dict()))
        if kind in {"all", "reference"}:
            for ref in self.references:
                score = len(terms & set(WORD_RE.findall(ref.title.lower())))
                if score:
                    rows.append((score, "reference", ref.to_dict()))
        rows.sort(key=lambda row: (-row[0], row[1], str(row[2].get("id") or row[2].get("name"))))
        return [{"kind": kind_, **payload} for _score, kind_, payload in rows[:limit]]

    # ------------------------------------------------------------------ coverage
    def plan(self, roles: list, limit_items: int = 12, limit_vectors: int = 6,
             languages=None) -> dict:
        plan = {
            "at": utc_now(),
            "corpus_sha256": self.digest,
            "items": {},
            "vectors": {},
            "roles": {},
        }
        for role in roles:
            slice_ = self.knowledge_for_role(role, limit_items, limit_vectors,
                                             languages=languages)
            item_ids = [row["id"] for row in slice_["checklist_items"]]
            vector_ids = [row["id"] for row in slice_["vectors"]]
            plan["roles"][role.id] = {
                "checklist_items": item_ids,
                "vectors": vector_ids,
            }
            for row in slice_["checklist_items"]:
                plan["items"][row["id"]] = {
                    "role": role.id, "text": row["text"], "checklist": row["checklist"],
                    "severity": row["severity"],
                }
            for row in slice_["vectors"]:
                plan["vectors"][str(row["id"])] = {
                    "role": role.id, "title": row["title"], "severity": row["severity"],
                    "category": row["category"],
                }
        return plan

    def coverage(self, store, plan: dict | None = None) -> dict:
        plan = plan or {}
        cited_items: dict[str, list[str]] = {}
        cited_vectors: dict[str, list[str]] = {}
        claims = store.all()
        for claim in claims:
            for item_id in claim.get("checklist_items") or []:
                cited_items.setdefault(str(item_id), []).append(claim["id"])
            for vector_id in claim.get("vectors") or []:
                cited_vectors.setdefault(str(vector_id), []).append(claim["id"])

        def status_for(ids: list[str]) -> tuple[str, list[str]]:
            if not ids:
                return "untested", []
            statuses = []
            for cid in ids:
                try:
                    statuses.append(store.get(cid)["status"])
                except Exception:  # noqa: BLE001
                    continue
            for candidate, label in (
                ("poc-confirmed", "finding"),
                ("statically-confirmed", "finding"),
                ("partially-confirmed", "finding-partial"),
                ("unconfirmed-theoretical", "theoretical"),
                ("rejected", "tested"),
                ("challenged", "in-progress"),
                ("rebutted", "in-progress"),
                ("unverified", "in-progress"),
            ):
                if candidate in statuses:
                    return label, ids
            return "in-progress", ids

        def summarize(planned: dict, cited: dict, key_name: str) -> dict:
            rows = []
            counts = {"finding": 0, "finding-partial": 0, "theoretical": 0,
                      "tested": 0, "in-progress": 0, "untested": 0}
            for key, meta in planned.items():
                ids = cited.get(str(key), [])
                status, _ = status_for(ids)
                counts[status] += 1
                rows.append({key_name: key, "role": meta.get("role"), "status": status,
                             "claims": ids, **{k: v for k, v in meta.items() if k not in {key_name, "role"}}})
            resolved = sum(counts[k] for k in ("finding", "finding-partial", "theoretical", "tested"))
            total = len(planned) or 1
            return {
                "planned": len(planned),
                "counts": counts,
                "resolved": resolved,
                "ratio": round(resolved / total, 4),
                "untested": [row[key_name] for row in rows if row["status"] == "untested"],
                "rows": rows,
            }

        items = summarize(plan.get("items") or {}, cited_items, "id")
        vectors = summarize(plan.get("vectors") or {}, cited_vectors, "id")
        extra_items = sorted(set(cited_items) - set(plan.get("items") or {}))
        extra_vectors = sorted(set(cited_vectors) - set(plan.get("vectors") or {}))
        return {
            "at": utc_now(),
            "corpus_sha256": plan.get("corpus_sha256") or self.digest,
            "items": items,
            "vectors": vectors,
            "extra_items": extra_items,
            "extra_vectors": extra_vectors,
            "total_resolved": items["resolved"] + vectors["resolved"],
            "total_planned": items["planned"] + vectors["planned"],
            "note": (
                "Coverage counts the selected plan only. 'tested' means a claim cited the item and "
                "was rejected; it is not proof that the control is absent everywhere. 'untested' "
                "means no claim cited it; it is not a clean result."
            ),
        }

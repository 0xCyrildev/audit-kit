"""Enumerators for the four audit lenses: properties, failure modes, code, spec statements.

fourfold's recall argument is that enumeration is cheap relative to auditing, and that a human
can see a gap in a short list far better than in a stream of findings. So the harness builds the
lists from material it can cite - the vendored corpus, the target manifest, the target's own
documents - rather than from a model's memory. Every item is append-only and carries its source.

The lists are deliberately small. A property is mechanism level, a failure mode is pattern
level; a list that descends to individual bugs has reinvented auditing as a side effect of
enumeration, and the auditor that receives it will scan instead of read.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import properties as P
from .util import tokens

# One mechanism-level property per checklist family. These are the corpus's own families, so a
# property is never invented from nothing: it is the invariant the family exists to defend.
CHECKLIST_PROPERTIES = {
    "01": "Account validation: every instruction validates the accounts it trusts before use.",
    "02": "Instruction authority: privileged state changes require the documented signer.",
    "03": "Arithmetic safety: every value computation on attacker-influenced input is checked.",
    "04": "Cross-program invocation: CPI targets, accounts and PDAs are validated, not assumed.",
    "05": "State machine: only the documented transitions are reachable, and none is skipped.",
    "06": "Economic logic: fees, rewards and share accounting conserve value across operations.",
    "07": "Program authority: upgrade and admin powers are bounded and cannot be seized.",
    "08": "Type safety: runtime values are validated before they are trusted as typed values.",
    "09": "Server-side authorization: every object access is checked against the caller's identity.",
    "10": "Client trust boundary: the client never holds a secret the server relies on.",
    "11": "Supply chain: every dependency and artifact is the one that was reviewed.",
    "12": "Secrets: no credential is committed, logged, or reachable from a client bundle.",
    "13": "Deployment: the running configuration is the hardened configuration.",
    "14": "Dynamic execution: no attacker-influenced string reaches an interpreter.",
    "15": "Language safety: parsing, encoding and comparison behave as their callers assume.",
    "16": "Verification: the properties the design claims are actually exercised by tests.",
    "17": "Observability: security-relevant events are recorded and cannot be repudiated.",
    "18": "Data lifecycle: personal data is minimized, retained only as declared, and erasable.",
    "19": "Agent boundary: model output is data, never an instruction with the agent's authority.",
    "20": "Off-chain service: RPC, queue and cache inputs are validated like any other input.",
}

# Language-independent boundary properties, keyed by asset kind. A target with a web API and a
# mobile client gets both; the list is small because these are the properties everything else
# decomposes from, not a catalogue of bugs.
KIND_PROPERTIES = {
    "web2": [
        "Authentication: a request acts only for the identity its session proves.",
        "Object authorization: an identifier in the request never substitutes for an ownership check.",
        "Value flow: money and credits move only when the server, not the client, decided the amount.",
        "Input trust: every field from the request is validated before it reaches a sink.",
        "Tenant isolation: no request can read or write another tenant's state.",
    ],
    "mobile": [
        "Secret storage: key material lives in platform secure storage, never in plain caches.",
        "Transport: every backend call authenticates the server and carries the session.",
        "Client integrity: a tampered client cannot mint authority the server would not grant.",
    ],
    "evm": [
        "Value conservation: no path creates or destroys value outside the documented issuance.",
        "External call safety: state is consistent before control leaves the contract.",
        "Access control: privileged entry points require their documented role.",
        "Oracle input: prices are validated for staleness and manipulation before use.",
    ],
    "move": [
        "Object ownership: only the module that owns a capability can exercise it.",
        "Resource lifecycle: an object cannot be reused, duplicated, or left unowned.",
        "Composability: a programmable transaction cannot violate a per-call invariant.",
    ],
    "rust": [
        "Signer authority: a state change requires the signer the program documents.",
        "Account binding: an account is validated against the owner, mint and PDA it must have.",
        "Panic safety: attacker input cannot abort an instruction the protocol needs.",
    ],
}

# Attack classes with no vendored vector still deserve a pattern-level entry: the class exists
# in the claim vocabulary, so an auditor can file it, and a list that cannot represent a class
# it accepts findings for is a blind spot by construction.
ATTACK_PATTERNS = {
    "authz_idor": "Object identifier trusted from the request without an ownership check",
    "authz_bola": "Function-level authorization missing on an object-scoped endpoint",
    "authz_bfla": "Privileged field or action reachable by a lower-privileged caller",
    "authn_session": "Session token accepted after logout, rotation, or expiry",
    "authn_jwt": "Token claims trusted without signature, audience, or expiry validation",
    "mass_assignment": "Request body bound to a privileged field the caller may not set",
    "rate_limit": "Security-relevant action has no limit on attempts per identity",
    "info_leak": "Response or log discloses data the caller is not entitled to",
    "path_traversal": "Attacker-influenced path escapes its intended directory",
    "ssrf": "Attacker-influenced URL reaches an internal service or metadata endpoint",
    "injection_sql": "Attacker-influenced string reaches a SQL parser as code",
    "injection_command": "Attacker-influenced string reaches a shell or process spawn",
    "injection_template": "Attacker-influenced string reaches a template evaluator",
    "deserialization": "Untrusted bytes are deserialized into an object with behavior",
    "prototype_pollution": "Attacker-controlled keys are merged into an object prototype",
    "race_condition": "Two requests interleave between a check and the state change it guards",
    "business_logic": "A documented business rule is enforced only in the client",
    "price_manipulation": "A price or quote is trusted without checking its source or freshness",
    "fee_extraction": "A fee path can be made to pay more or less than the documented amount",
    "missing_signer": "A state change does not require the documented signer",
    "account_confusion": "An account of the wrong type or owner is accepted where one is required",
    "ownership_validation": "An account or object is used without validating its owner",
    "arithmetic": "A value computation overflows, underflows, or loses precision",
    "dos": "Attacker input makes a shared resource unavailable or unbounded",
    "resource_exhaustion": "An unbounded allocation is driven by attacker-controlled size",
    "secrets_exposure": "A credential is reachable from a client bundle, log, or repository",
    "supply_chain": "A dependency or artifact is trusted without pinning or verification",
    "xss": "Attacker-influenced content is rendered as executable markup",
    "csrf": "A state-changing request is accepted without proof of user intent",
    "postmessage": "A cross-origin message is acted on without checking its origin",
    "graphql": "A query shape bypasses the authorization the REST path enforces",
    "storage_misconfig": "Stored data or backups are readable beyond their intended principals",
    "cloud_metadata": "A request path reaches the cloud instance metadata service",
    "weak_randomness": "A security value is derived from a predictable source",
    "nonce_reuse": "A nonce or IV repeats under the same key",
    "signature": "A signature is accepted without binding it to the intended message and key",
    "replay": "A valid signed message can be replayed outside its intended context",
    "reentrancy": "Control leaves the contract before its state is finalized",
    "oracle_manipulation": "An oracle reading is manipulable within one transaction",
    "flash_loan": "Borrowed capital within one transaction changes a protocol invariant",
    "governance": "A governance action can be taken without its documented threshold",
    "proxy_storage": "Proxy and implementation storage layouts disagree",
    "uninitialized_impl": "An implementation contract is left initializable by anyone",
    "delegatecall": "A delegatecall target or calldata is attacker-influenced",
    "unsafe_ub": "Unsafe code relies on an invariant the caller can violate",
    "ffi_boundary": "A foreign call's return value or lifetime is trusted unchecked",
    "panic_dos": "Attacker input reaches a panicking path on a required route",
    "object_capability": "A capability is obtained without the module that must grant it",
    "uid_lifecycle": "A UID is reused or an object outlives its owner",
    "shared_object_race": "Two transactions race on a shared object's version",
    "ptb_composability": "A programmable transaction composes calls into an invalid state",
    "hot_potato": "A hot potato is consumed without its required completion",
    "timing_side_channel": "Secret-dependent work is observable through timing",
}

ONCHAIN_CLASSES = {
    "reentrancy", "oracle_manipulation", "flash_loan", "governance", "fee_extraction",
    "proxy_storage", "uninitialized_impl", "access_control", "signature", "replay",
    "delegatecall", "object_capability", "uid_lifecycle", "shared_object_race",
    "ptb_composability", "hot_potato", "missing_signer", "account_confusion",
    "ownership_validation", "arithmetic", "resource_exhaustion", "unsafe_ub",
    "ffi_boundary", "panic_dos",
}
ONCHAIN_LANGS = {"rust", "solidity", "move"}

# Path and symbol terms that mark a place where a bug is expensive. This is a prior for
# ordering dispatches, never a claim about the code.
RISK_TERMS = {
    5: ("auth", "session", "token", "sign", "key", "wallet", "transfer", "payment", "pay",
        "kyc", "admin", "withdraw", "deposit", "fee", "balance", "credit", "owner", "permission",
        "role", "mint", "swap", "quote", "order", "webhook"),
    4: ("route", "router", "controller", "handler", "middleware", "upload", "proxy", "sql",
        "query", "exec", "eval", "crypto", "random", "encrypt", "decrypt", "parse", "deserialize",
        "invoke", "cpi", "account", "instruction", "validate"),
}

SYMBOL_PATTERNS = {
    "typescript": [
        (re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+(\w+)"), "function"),
        (re.compile(r"^\s*(?:export\s+)?class\s+(\w+)"), "class"),
        (re.compile(r"^\s*(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s*)?\("), "function"),
        (re.compile(r"^\s*(?:export\s+)?(?:const|let)\s+(\w+)\s*=\s*(?:async\s*)?\w+\s*=>"), "function"),
        (re.compile(r"^\s*(?:router|app)\.(get|post|put|patch|delete)\(\s*['\"]([^'\"]+)"), "route"),
    ],
    "javascript": [
        (re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+(\w+)"), "function"),
        (re.compile(r"^\s*(?:export\s+)?class\s+(\w+)"), "class"),
        (re.compile(r"^\s*(?:router|app)\.(get|post|put|patch|delete)\(\s*['\"]([^'\"]+)"), "route"),
    ],
    "python": [
        (re.compile(r"^\s*(?:async\s+)?def\s+(\w+)"), "function"),
        (re.compile(r"^\s*class\s+(\w+)"), "class"),
        (re.compile(r"^\s*@\w+\.(?:route|get|post|put|patch|delete)\(\s*['\"]([^'\"]+)"), "route"),
    ],
    "rust": [
        (re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+(\w+)"), "function"),
        (re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?struct\s+(\w+)"), "struct"),
        (re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?impl(?:<[^>]*>)?\s+(\w+)"), "impl"),
    ],
    "solidity": [
        (re.compile(r"^\s*function\s+(\w+)"), "function"),
        (re.compile(r"^\s*(?:abstract\s+)?contract\s+(\w+)"), "contract"),
        (re.compile(r"^\s*modifier\s+(\w+)"), "modifier"),
    ],
    "move": [
        (re.compile(r"^\s*(?:public\s+)?(?:entry\s+)?fun\s+(\w+)"), "function"),
        (re.compile(r"^\s*struct\s+(\w+)"), "struct"),
    ],
    "go": [
        (re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?(\w+)"), "function"),
        (re.compile(r"^\s*type\s+(\w+)\s+struct"), "struct"),
    ],
    "java": [
        (re.compile(r"^\s*(?:public|private|protected).*\s(\w+)\s*\("), "method"),
        (re.compile(r"^\s*(?:public|private)?\s*class\s+(\w+)"), "class"),
    ],
    "ruby": [
        (re.compile(r"^\s*def\s+(\w+)"), "method"),
        (re.compile(r"^\s*class\s+(\w+)"), "class"),
    ],
    "php": [
        (re.compile(r"^\s*(?:public|private|protected)?\s*function\s+(\w+)"), "function"),
        (re.compile(r"^\s*class\s+(\w+)"), "class"),
    ],
}

TEST_PATH_RE = re.compile(r"(^|/)(tests?|__tests__|spec|fixtures?|mocks?|e2e)(/|$)|\.(test|spec)\.")
DOC_SUFFIXES = {".md", ".txt", ".rst"}
NORMATIVE_RE = re.compile(
    r"\b(must|shall|never|always|guarantee[sd]?|ensure[sd]?|required?|only)\b", re.IGNORECASE
)


# --------------------------------------------------------------------------- helpers
def _risk(text: str) -> int:
    low = (text or "").lower()
    for score in (5, 4):
        if any(term in low for term in RISK_TERMS[score]):
            return score
    return 3


def _asset_kinds(assets) -> set:
    kinds = set()
    for asset in assets or []:
        raw = str(asset.get("kind") or "").lower()
        if raw in KIND_PROPERTIES:
            kinds.add(raw)
        elif raw in {"api", "backend", "web", "website", "service"}:
            kinds.add("web2")
        elif raw in {"client", "app", "ios", "android"}:
            kinds.add("mobile")
        elif raw in {"program", "contract", "smart_contract", "solana", "evm"}:
            kinds.add("evm" if "evm" in raw or "sol" in raw else "rust")
    return kinds


def _covered(existing: list, text: str, threshold: float = 0.5) -> bool:
    """True when an existing item is the same item, not merely in the same neighbourhood.

    Two shared words are not a duplicate: "trusted without signature" and "trusted without an
    ownership check" share ``trusted`` and ``without`` and describe different failures. The
    test is Jaccard, or containment of the smaller text, so a short label cannot swallow a
    longer description that happens to mention it.
    """
    want = tokens(text)
    if not want:
        return False
    for item in existing:
        have = tokens(item.get("text", ""))
        if not have:
            continue
        if len(want & have) / len(want | have) >= threshold:
            return True
        shared = want & have
        if len(shared) >= 3 and len(shared) / min(len(want), len(have)) >= 0.6:
            return True
    return False


# --------------------------------------------------------------------------- properties
def properties_items(kb, assets, languages, statement: str, existing=None) -> list:
    """Mechanism-level properties from the corpus families and the asset boundaries."""
    existing = existing or []
    out = []
    kinds = _asset_kinds(assets)
    langs = {str(lang).lower() for lang in (languages or [])}
    numbers = set()
    if kb is not None:
        numbers = set(kb.checklists)
    for number in sorted(numbers):
        text = CHECKLIST_PROPERTIES.get(number)
        if not text:
            continue
        # A family for a language the target does not have would scope work that cannot exist.
        if number in {"01", "02", "03", "04", "05", "06", "07", "20"} and not (langs & ONCHAIN_LANGS):
            continue
        if number == "08" and "typescript" not in langs:
            continue
        if number == "14" and "python" not in langs:
            continue
        if _covered(out, text):
            continue
        out.append({"list": "property", "text": text, "risk": 5 if number in
                    {"01", "02", "03", "06", "07", "09"} else 4,
                    "source": f"checklist:{number}", "attack_class": None})
    for kind in sorted(kinds):
        for text in KIND_PROPERTIES.get(kind, []):
            if _covered(out, text):
                continue
            out.append({"list": "property", "text": text, "risk": 5,
                        "source": f"asset-kind:{kind}", "attack_class": None})
    return out


def pull_properties(existing, failure_modes) -> list:
    """Bubble up: a failure mode with no property covering it implies a missing property."""
    out = []
    for item in failure_modes:
        text = ATTACK_PATTERNS.get(str(item.get("attack_class") or ""))
        if not text:
            continue
        if _covered(out, text):
            continue
        if _covered(existing + out, item.get("text", "")):
            continue
        out.append({"list": "property", "text": text, "risk": item.get("risk", 3),
                    "source": f"bubble:{item.get('id') or item.get('text', '')[:24]}",
                    "attack_class": item.get("attack_class")})
    return out


# --------------------------------------------------------------------------- failure modes
def failure_mode_items(kb, languages, existing=None) -> list:
    """Pattern-level failure modes from the vendored vectors and the attack vocabulary."""
    existing = existing or []
    out = []
    if kb is not None:
        for vector in sorted(kb.vectors.values(), key=lambda v: v.id):
            classes = list(vector.attack_classes)
            if not classes:
                continue
            if set(classes) <= ONCHAIN_CLASSES and not ({str(x).lower() for x in languages or []}
                                                         & ONCHAIN_LANGS):
                continue
            text = vector.title.strip().rstrip(".")
            if not text:
                continue
            if _covered(out, text):
                continue
            out.append({
                "list": "failure_mode", "text": text,
                "attack_class": classes[0], "risk": max(1, min(5, round(vector.severity / 2))),
                "source": f"vector:{vector.id}",
            })
    known = {item.get("attack_class") for item in existing + out}
    for attack_class, text in sorted(ATTACK_PATTERNS.items()):
        if attack_class in known:
            continue
        if attack_class in ONCHAIN_CLASSES and not ({str(x).lower() for x in languages or []}
                                                   & ONCHAIN_LANGS):
            continue
        if _covered(out, text):
            continue
        out.append({"list": "failure_mode", "text": text, "attack_class": attack_class,
                    "risk": _risk(text), "source": "attack-class"})
    return out


# --------------------------------------------------------------------------- code locations
def _symbols(path: Path, lang: str, max_symbols: int = 12) -> list:
    patterns = SYMBOL_PATTERNS.get(lang) or []
    if not patterns:
        return []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    found = []
    for number, line in enumerate(lines, 1):
        if len(line) > 400:
            continue
        for pattern, kind in patterns:
            match = pattern.search(line)
            if not match:
                continue
            if kind == "route":
                method, route = match.group(1).upper(), match.group(2)
                found.append({"name": f"{method} {route}", "kind": "route",
                              "line": number, "line_text": line.strip()})
            else:
                found.append({"name": match.group(1), "kind": kind, "line": number,
                              "line_text": line.strip()})
            break
    # Deduplicate by name, keeping the first declaration, and order by risk then line.
    seen, unique = set(), []
    for row in found:
        if row["name"] in seen:
            continue
        seen.add(row["name"])
        unique.append(row)
    unique.sort(key=lambda r: (-_risk(r["name"] + " " + r["line_text"]), r["line"]))
    return unique[:max_symbols]


def code_location_items(manifest: dict, target_root, max_files=None, max_symbols=12) -> list:
    root = Path(target_root)
    out = []
    files = [node for node in (manifest.get("files") or [])
             if node.get("props", {}).get("lang") in P_SOURCE_LANGS
             and not TEST_PATH_RE.search(node["label"])]
    files.sort(key=lambda node: (-_risk(node["label"]), -node["props"].get("bytes", 0),
                                 node["label"]))
    if max_files:
        files = files[:max_files]
    for node in files:
        rel = node["label"]
        lang = node["props"]["lang"]
        path = root / rel
        symbols = _symbols(path, lang, max_symbols=max_symbols)
        risk = _risk(rel)
        if not symbols:
            out.append({
                "list": "code_location", "text": f"{rel} — module-level code; read it whole",
                "path": rel, "risk": risk, "source": "surface",
            })
            continue
        for row in symbols:
            kind = row["kind"]
            if kind == "route":
                text = f"{row['name']} — route handler, line {row['line']}"
            else:
                text = (f"{kind} {row['name']} — declared at line {row['line']}; "
                        f"read its validation and callers")
            out.append({
                "list": "code_location", "text": text, "path": rel, "line": row["line"],
                "symbol": row["name"], "risk": _risk(rel + " " + row["name"]),
                "source": f"surface:{lang}",
            })
    return out


P_SOURCE_LANGS = {"typescript", "javascript", "rust", "solidity", "move", "sql", "python",
                  "go", "java", "ruby", "php"}


# --------------------------------------------------------------------------- spec statements
def spec_statement_items(target_root, manifest: dict, max_statements: int = 200) -> list:
    """Normative statements quoted verbatim from the target's own documents."""
    root = Path(target_root)
    docs = [node["label"] for node in (manifest.get("files") or [])
            if node["props"].get("lang") == "markdown"]
    docs.sort(key=lambda rel: (0 if re.search(r"(readme|security|spec|design|arch)", rel, re.I)
                               else 1, len(rel), rel))
    out = []
    seen = set()
    for rel in docs:
        path = root / rel
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for number, line in enumerate(lines, 1):
            text = " ".join(line.strip().lstrip("-*#> ").split())
            if not (40 <= len(text) <= 400):
                continue
            if not NORMATIVE_RE.search(text):
                continue
            if text.lower().startswith(("http", "see ", "e.g.")):
                continue
            key = text.lower()
            if key in seen:
                continue
            seen.add(key)
            descriptor = " ".join(text.split()[:10]).rstrip(".,;:")
            out.append({
                "list": "spec_statement",
                "text": f"{descriptor}…",
                "quote": text,
                "doc": rel,
                "risk": 3,
                "source": f"{rel}:{number}",
            })
            if len(out) >= max_statements:
                return out
    return out


# --------------------------------------------------------------------------- driver
def run(root, list_name: str, kb=None, assets=None, languages=None, manifest=None,
        target_root=None, statement: str = "", max_files=None) -> dict:
    """Generate one list and append it. Existing items are read for dedupe and bubbling."""
    existing = P.load(root)
    if list_name == "property":
        items = properties_items(kb, assets or [], languages or [], statement, existing)
        if not items:
            items = pull_properties(existing, [i for i in existing
                                               if i.get("list") == "failure_mode"])
    elif list_name == "failure_mode":
        items = failure_mode_items(kb, languages or [], existing)
    elif list_name == "code_location":
        if manifest is None or target_root is None:
            raise ValueError("code_location enumeration needs a manifest and a target root")
        items = code_location_items(manifest, target_root, max_files=max_files)
    elif list_name == "spec_statement":
        if manifest is None or target_root is None:
            raise ValueError("spec_statement enumeration needs a manifest and a target root")
        items = spec_statement_items(target_root, manifest)
    else:
        raise ValueError(f"unknown list {list_name!r}")
    result = P.append_many(root, items, target_root=target_root)
    return {
        "list": list_name,
        "generated": len(items),
        "stored": len(result["stored"]),
        "duplicates": len(result["duplicates"]),
        "refused": result["refused"],
        "ids": [row["id"] for row in result["stored"]],
    }

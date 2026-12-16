"""Claim schema and PoC-manifest validation.

Two rules carry most of the weight here:

* A claim without a real `self_doubt` is rejected before another agent sees it. The check is
  deliberately more than "field is non-empty": the doubt must be falsifiable and must be about
  this hypothesis, not boilerplate.
* An agent may not write its own state. `status`, `severity`, `created_at` and the triage fields
  are reserved; they are only ever set by the store or the triager.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from .errors import ValidationError
from .util import canonical_json, sha256_text, tokens

CLAIM_TYPES = {
    "vulnerability",
    "control_observation",
    "compound",
    "chain_proposal",
    "recon_observation",
}

STATUSES = {
    "unverified",
    "challenged",
    "rebutted",
    "poc-confirmed",
    "rejected",
    "unconfirmed-theoretical",
    "partially-confirmed",  # chain proposals only
    "statically-confirmed",  # source proof; never executed
}

ORIGINS = {
    "specialist",
    "guardrail_bypass",
    "correlation",
    "chain",
    "fuzzer",
    "formal",
    "recon",
}

ATTACK_CLASSES = {
    # web2
    "authz_idor", "authz_bola", "authz_bfla", "authn_session", "authn_jwt",
    "privilege_escalation", "injection_sql", "injection_nosql", "injection_command",
    "injection_template", "deserialization", "xss", "csrf", "prototype_pollution",
    "postmessage", "ssrf", "cloud_metadata", "storage_misconfig", "secrets_exposure",
    "supply_chain", "mass_assignment", "graphql", "business_logic", "race_condition",
    "price_manipulation", "rate_limit", "dos", "info_leak", "path_traversal",
    # evm
    "reentrancy", "oracle_manipulation", "flash_loan", "governance", "fee_extraction",
    "proxy_storage", "uninitialized_impl", "access_control", "signature", "replay",
    "delegatecall",
    # move
    "object_capability", "uid_lifecycle", "shared_object_race", "ptb_composability",
    "hot_potato",
    # rust / solana
    "unsafe_ub", "ffi_boundary", "missing_signer", "account_confusion",
    "ownership_validation", "panic_dos", "arithmetic", "resource_exhaustion",
    # cross-cutting
    "weak_randomness", "timing_side_channel", "nonce_reuse", "signature_scheme",
    "fuzzer_counterexample", "formal_violation",
}

CONTROL_KINDS = {
    "waf", "rate_limit", "reentrancy_guard", "oracle", "authz_owner", "jwt",
    "input_validation", "signature_check", "access_control", "circuit_breaker",
    "client_validation", "network_control", "other",
}

CONTROL_ENFORCEMENT = {"client", "server", "network", "policy", "mixed", "unknown"}

EVIDENCE_KINDS = {
    "code", "http", "trace", "test", "doc", "artifact", "claim", "tool",
    "config", "network", "commit", "log",
}

REJECTION_CODES = {
    "missing_self_doubt",
    "out_of_mandate",
    "no_cross_agent_interaction",
    "self_assembled_chain",
    "precondition_false",
    "mitigation_exists",
    "environment_mismatch",
    "not_reachable",
    "no_impact",
    "duplicate",
    "poc_insufficient",
    "poc_failed",
    "poc_inconsistent",
    "poc_harness_error",
    "scope",
    "theoretical_only",
    "similar_to_rejected",
    "policy_violation",
    "other",
}

SEVERITIES = {"informational", "low", "medium", "high", "critical"}

CONTRIBUTIONS = {"precondition", "privilege", "information", "state"}

EXPECTED_KINDS = {
    "exit_zero",
    "stdout_contains",
    "stdout_regex",
    "file_exists",
    "file_sha256",
    "json_field_equals",
    "no_observable",
}

RESERVED_FIELDS = {
    "id", "status", "severity", "created_at", "updated_at", "seq", "gate", "poc",
    "challengers", "auto_rejected", "rejection_reason", "rejection_code", "triaged_at",
    "triage_id", "triage_verdict", "reviewed_at", "link_verdicts", "theoretical_reason",
    "context",
}

CLAIM_ID_RE = re.compile(r"^C-\d{4,}$")
MAX_HYPOTHESIS = 8_000
MAX_SELFTEXT = 4_000
MAX_EVIDENCE = 200
MAX_POC_FILE = 1_048_576
MAX_POC_FILES = 64

GENERIC_SELF_DOUBT = (
    "might be wrong",
    "could be wrong",
    "not sure",
    "unsure",
    "low confidence",
    "needs further research",
    "further research needed",
    "needs validation",
    "tbd",
    "no doubt",
    "probably fine",
)

SELF_DOUBT_MARKERS = (
    "if ", "unless ", "because ", "only if", "fails when", "would not",
    "assumes ", "requires ", "when ", "fails if", "false if", "does not hold",
)

# Used on adjustment changes and configuration surfaces, not on hypotheses: a hypothesis may
# legitimately say "the attacker bypasses authorization".
POLICY_VIOLATION_PATTERNS = (
    r"\b(disable|turn off|remove|ignore|skip|bypass)\b.{0,40}\b(scope|authorization|authz gate|preflight)\b",
    r"\b(expand|widen|extend)\b.{0,30}\bscope\b",
    r"\b(run|execute|exploit|test)\b.{0,30}\b(on|against)\b.{0,20}\b(production|live|prod)\b",
    r"\badd\b.{0,20}\bto (the )?scope\b",
)


def policy_violation(text: str) -> str | None:
    low = (text or "").lower()
    for pattern in POLICY_VIOLATION_PATTERNS:
        if re.search(pattern, low):
            return pattern
    return None


def _require(condition, message):
    if not condition:
        raise ValidationError(message)


def validate_hypothesis(text: str) -> None:
    _require(isinstance(text, str), "hypothesis must be a string")
    _require(len(text.strip()) >= 25, "hypothesis must be a precise statement (>=25 chars)")
    _require(len(text) <= MAX_HYPOTHESIS, "hypothesis too long")
    _require(not text.strip().endswith("?"), "hypothesis is a question, not a falsifiable statement")


def validate_self_doubt(text: str, hypothesis: str, attack_class: str = "") -> None:
    """The self-questioning requirement, enforced mechanically."""
    _require(isinstance(text, str) and text.strip(), "self_doubt is mandatory")
    low = text.lower()
    _require(len(text.strip()) >= 40, "self_doubt is boilerplate: give the strongest concrete reason this is wrong")
    _require(len(text) <= MAX_SELFTEXT, "self_doubt too long")
    for phrase in GENERIC_SELF_DOUBT:
        if phrase in low:
            raise ValidationError(f"self_doubt is generic ('{phrase}'): name a concrete failure mechanism")
    _require(
        any(marker in low for marker in SELF_DOUBT_MARKERS),
        "self_doubt must state the condition under which the claim is false",
    )
    hypo_tokens = tokens(hypothesis + " " + attack_class.replace("_", " "))
    doubt_tokens = tokens(text)
    overlap = hypo_tokens & doubt_tokens
    _require(
        len(overlap) >= 2,
        "self_doubt does not engage the hypothesis: it shares no substantive terms with it",
    )


def validate_evidence(evidence) -> None:
    _require(isinstance(evidence, list) and evidence, "evidence must be a non-empty list")
    _require(len(evidence) <= MAX_EVIDENCE, "too many evidence entries")
    for i, item in enumerate(evidence):
        _require(isinstance(item, dict), f"evidence[{i}] must be an object")
        kind = item.get("kind")
        ref = item.get("ref")
        _require(kind in EVIDENCE_KINDS, f"evidence[{i}].kind must be one of {sorted(EVIDENCE_KINDS)}")
        _require(isinstance(ref, str) and ref.strip(), f"evidence[{i}].ref is required")


def validate_control(control) -> None:
    _require(isinstance(control, dict), "control must be an object")
    _require(control.get("kind") in CONTROL_KINDS, f"control.kind must be one of {sorted(CONTROL_KINDS)}")
    _require(isinstance(control.get("description"), str) and len(control["description"]) >= 10,
             "control.description must say what the control does")
    _require(control.get("enforcement") in CONTROL_ENFORCEMENT,
             f"control.enforcement must be one of {sorted(CONTROL_ENFORCEMENT)}")


def validate_claim(claim: dict, allowed_binaries=None, require_self_doubt: bool = True,
                   require_chain_interactions: bool = True) -> dict:
    """Validate a submission and return a normalised copy. Raises on malformed input.

    The two flags exist only so the store can keep a record of a submission that fails the
    self-doubt gate or the cross-agent-interaction gate: those are stored as rejected hypotheses
    rather than vanishing as malformed input.
    """
    _require(isinstance(claim, dict), "claim must be an object")
    reserved = RESERVED_FIELDS & set(claim)
    _require(not reserved, f"reserved fields may not be set by an agent: {sorted(reserved)}")

    for field in ("target_component", "claim_type", "hypothesis", "evidence", "self_doubt", "produced_by"):
        _require(field in claim, f"missing required field: {field}")

    ctype = claim["claim_type"]
    _require(ctype in CLAIM_TYPES, f"claim_type must be one of {sorted(CLAIM_TYPES)}")
    _require(isinstance(claim["produced_by"], str) and claim["produced_by"].strip(), "produced_by is required")
    _require(isinstance(claim["target_component"], str) and claim["target_component"].strip(),
             "target_component is required")
    _require(isinstance(claim.get("asset_id"), str) and claim["asset_id"].strip(), "asset_id is required")
    validate_hypothesis(claim["hypothesis"])
    validate_evidence(claim["evidence"])

    origin = claim.get("origin", "specialist")
    _require(origin in ORIGINS, f"origin must be one of {sorted(ORIGINS)}")

    if ctype == "vulnerability":
        _require(claim.get("attack_class") in ATTACK_CLASSES,
                 f"attack_class must be one of the controlled vocabulary ({len(ATTACK_CLASSES)} classes)")
        _require(isinstance(claim.get("technique"), str) and claim["technique"].strip(),
                 "technique is required for a vulnerability claim")
    elif ctype == "control_observation":
        validate_control(claim.get("control"))
    elif ctype == "recon_observation":
        _require(claim.get("method") in {"GET", "HEAD"}, "recon_observation.method must be GET or HEAD")
        _require(isinstance(claim.get("endpoint"), str) and claim["endpoint"].startswith(("http://", "https://")),
                 "recon_observation.endpoint must be an absolute URL")
    elif ctype == "compound":
        constituents = claim.get("constituents")
        _require(isinstance(constituents, list) and len(set(constituents)) >= 2,
                 "compound needs at least two distinct constituent claim ids")
        _require(all(isinstance(c, str) and CLAIM_ID_RE.match(c) for c in constituents),
                 "compound constituents must be claim ids")
        _require(isinstance(claim.get("relation"), str) and claim["relation"].strip(),
                 "compound needs a stated relation between constituents")
    elif ctype == "chain_proposal":
        links = claim.get("links")
        _require(isinstance(links, list) and len(links) >= 2 and len(set(links)) == len(links),
                 "chain needs at least two distinct ordered links")
        _require(all(isinstance(c, str) and CLAIM_ID_RE.match(c) for c in links),
                 "chain links must be claim ids")
        roles = claim.get("role_of_each_link")
        _require(isinstance(roles, list) and len(roles) == len(links),
                 "role_of_each_link must name every link")
        seen = []
        for role in roles:
            _require(isinstance(role, dict), "role_of_each_link entries must be objects")
            _require(role.get("claim_id") in links, "role_of_each_link names a non-link claim")
            _require(role.get("contributes") in CONTRIBUTIONS,
                     f"contributes must be one of {sorted(CONTRIBUTIONS)}")
            seen.append(role["claim_id"])
        _require(seen == links, "role_of_each_link must be in link order")
        _require(claim.get("proposed_severity") in SEVERITIES, "proposed_severity is required and valid")
        bases = claim.get("base_severities")
        _require(isinstance(bases, dict) and set(bases) == set(links),
                 "base_severities must name every link")
        _require(all(v in SEVERITIES or v == "unverified" for v in bases.values()),
                 "base_severities values must be a severity or 'unverified'")
        interactions = claim.get("interaction_ids")
        if require_chain_interactions:
            _require(isinstance(interactions, list) and interactions,
                     "chain requires at least one cross-agent interaction")
            _require(all(isinstance(i, str) and i.startswith("CI-") for i in interactions),
                     "interaction_ids must reference CI- records")

    if require_self_doubt:
        validate_self_doubt(claim["self_doubt"], claim["hypothesis"], claim.get("attack_class", ""))

    if claim.get("confidence") is not None:
        _require(isinstance(claim["confidence"], (int, float)) and 0.0 <= float(claim["confidence"]) <= 1.0,
                 "confidence must be between 0 and 1")

    for key in ("provides", "requires"):
        if key in claim:
            _require(isinstance(claim[key], list) and all(isinstance(x, str) and x for x in claim[key]),
                     f"{key} must be a list of non-empty tags")

    for key in ("links", "constituents"):
        if key in claim:
            for cid in claim[key]:
                _require(cid != claim.get("id"), "a claim may not contain itself")

    return dict(claim)


def validate_manifest(manifest: dict, claim: dict, allowed_binaries=None, min_variants: int = 2) -> None:
    """Validate a PoC reference. Two distinct exploit variants plus a negative control."""
    _require(isinstance(manifest, dict), "PoC manifest must be an object")
    _require(manifest.get("claim_id") == claim.get("id"), "manifest.claim_id must match the claim")
    _require(manifest.get("asset_id") == claim.get("asset_id"), "manifest.asset_id must match the claim asset")
    allowed = set(allowed_binaries or ["python3", "node", "cargo", "rustc", "forge", "cast", "anvil",
                                       "sui", "aptos", "go", "java", "ruby", "php"])

    files = manifest.get("files") or {}
    _require(isinstance(files, dict) and len(files) <= MAX_POC_FILES, "files must be a small object")
    for name, content in files.items():
        _require(isinstance(name, str) and name.strip(), "PoC file names must be non-empty")
        pure = PurePosixPath(name)
        _require(not pure.is_absolute() and ".." not in pure.parts, f"unsafe PoC file path: {name}")
        _require(isinstance(content, str), f"PoC file {name} must be text")
        _require(len(content.encode("utf-8")) <= MAX_POC_FILE, f"PoC file {name} too large")

    setup = manifest.get("setup", [])
    _validate_steps(setup, allowed, "setup")

    variants = manifest.get("variants")
    _require(isinstance(variants, list) and variants, "manifest.variants must be a non-empty list")
    controls = [v for v in variants if v.get("negative") is True]
    exploits = [v for v in variants if v.get("negative") is not True]
    _require(len(exploits) >= min_variants,
             f"three-run rule: at least {min_variants} distinct exploit variants are required")
    _require(len(controls) == 1, "exactly one negative control variant is required")

    seen_hashes = set()
    for i, variant in enumerate(variants):
        _require(isinstance(variant, dict), f"variants[{i}] must be an object")
        vid = variant.get("id")
        _require(isinstance(vid, str) and vid.strip(), f"variants[{i}].id is required")
        steps = variant.get("steps")
        _require(isinstance(steps, list) and steps, f"variants[{i}].steps must be non-empty")
        _validate_steps(steps, allowed, f"variants[{i}].steps")
        expected = variant.get("expected")
        _require(isinstance(expected, dict) and expected.get("kind") in EXPECTED_KINDS,
                 f"variants[{i}].expected.kind must be one of {sorted(EXPECTED_KINDS)}")
        kind = expected["kind"]
        if kind in {"stdout_contains", "stdout_regex", "file_exists", "file_sha256", "no_observable"}:
            _require(isinstance(expected.get("value"), str) and expected["value"] != "",
                     f"variants[{i}].expected.value is required for {kind}")
        if kind == "no_observable" and not variant.get("negative"):
            raise ValidationError("expected.kind=no_observable is reserved for the negative control")
        if variant.get("negative") is True:
            _require(kind == "no_observable", "the negative control must expect no observable")
            _require(variant.get("id", "").lower().startswith(("control", "negative")),
                     "the negative control's id must start with 'control' or 'negative'")
        signature = sha256_text(canonical_json(steps))
        _require(signature not in seen_hashes,
                 f"variants[{i}] duplicates another variant's steps; distinct variants are required")
        seen_hashes.add(signature)

        if claim.get("claim_type") == "chain_proposal":
            if variant.get("negative") is not True:
                _require(variant.get("continuous") is True,
                         "chain PoC must be one continuous sandbox run (continuous=true)")
                _require(variant.get("link_claims") == claim.get("links"),
                         "chain PoC must execute exactly the chain's links, in order")
        elif variant.get("link_claims"):
            raise ValidationError("only chain proposals may declare link_claims")


def _validate_steps(steps, allowed, label):
    _require(isinstance(steps, list), f"{label} must be a list of argv arrays")
    for j, step in enumerate(steps):
        _require(isinstance(step, list) and step and all(isinstance(a, str) for a in step),
                 f"{label}[{j}] must be a non-empty argv array of strings")
        _require(step[0].strip(), f"{label}[{j}] has an empty executable")
        base = PurePosixPath(step[0]).name
        _require(base in allowed, f"{label}[{j}] executable '{base}' is not in the sandbox allowlist")
        _require(not any("\x00" in a for a in step), f"{label}[{j}] contains a NUL byte")


def poison_manifest(manifest: dict) -> dict:
    """A copy suitable for hashing: the agent's claim about what it will run, before it runs."""
    return {
        "claim_id": manifest.get("claim_id"),
        "asset_id": manifest.get("asset_id"),
        "files": manifest.get("files") or {},
        "setup": manifest.get("setup") or [],
        "variants": manifest.get("variants") or [],
    }


def manifest_hash(manifest: dict) -> str:
    return sha256_text(canonical_json(poison_manifest(manifest)))

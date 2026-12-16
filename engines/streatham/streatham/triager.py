"""The triager: defaults to rejecting, and never trusts somebody else's run.

Given a claim and a PoC reference, it creates one fresh sandbox per variant, runs the setup and steps
itself, evaluates the observable, requires two distinct exploit variants plus a negative control, and
only then hands a verdict to the store. The store enforces the rest of the gate (challenge survived,
constituents confirmed, severity justified).

There is one deliberate naming resolution in this file. The brief asks for both "minimum 2 distinct
PoC variants" and a "3-variant rule"; those are implemented as **two distinct exploit variants plus
one negative control** — three runs, no claim confirmed on two.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import claims as C
from . import severity as S
from .errors import TriagerError, ValidationError
from .sandbox import SandboxManager
from .util import ensure_dir, read_json, sha256_text, utc_now, write_json

MIN_DISTINCT_VARIANTS = 2
NEGATIVE_CONTROLS = 1


class Triager:
    def __init__(self, store, sandbox: SandboxManager, verbosity, clock=utc_now):
        self.store = store
        self.sandbox = sandbox
        self.verbosity = verbosity
        self.clock = clock
        self.poc_root = ensure_dir(store.root / "poc")

    # ------------------------------------------------------------------ public API
    def triage(self, claim_id: str, manifest=None, manifest_path=None, severity=None,
               justification=None, trigger_preconditions=None, exploit_path=None,
               root_cause=None, root_cause_fix=None, impact=None, similarity_review=None,
               tested_by=None) -> dict:
        claim = self.store.get(claim_id)
        if claim["status"] != "rebutted":
            raise TriagerError(
                f"{claim_id} is {claim['status']}; poc-confirmed requires 'rebutted' after adversarial challenge"
            )
        if claim.get("claim_type") in {"compound", "chain_proposal"}:
            links = claim.get("constituents") if claim["claim_type"] == "compound" else claim.get("links")
            unconfirmed = [cid for cid in links if self.store.get(cid)["status"] != "poc-confirmed"]
            if unconfirmed:
                return self._unclear(claim, f"constituent/link not independently confirmed: {unconfirmed}",
                                     "insufficient")
        if manifest is None:
            if not manifest_path:
                raise TriagerError("a PoC manifest path or object is required")
            manifest = read_json(Path(manifest_path))
        if not manifest:
            raise TriagerError("PoC manifest is empty")
        try:
            C.validate_manifest(manifest, claim, allowed_binaries=self.sandbox.allowed_binaries,
                                min_variants=MIN_DISTINCT_VARIANTS)
        except ValidationError as exc:
            return self._unclear(claim, f"PoC manifest invalid: {exc}", "insufficient")

        manifest_hash = C.manifest_hash(manifest)
        frozen = (claim.get("flags") or {}).get("poc_manifest_sha256")
        if frozen and frozen != manifest_hash:
            return self._unclear(
                claim,
                "the manifest handed to the triager is not the manifest frozen at submission; "
                "a PoC may not be swapped after a challenge",
                "unclear",
            )
        claim_dir = ensure_dir(self.poc_root / claim_id)
        write_json(claim_dir / "manifest.json", manifest)

        similar = self.store.similar_rejections(claim)
        if similar and not str(similarity_review or "").strip():
            return self._unclear(
                claim,
                "structurally similar prior rejection(s) exist and no similarity_review was supplied: "
                + ", ".join(f"{s['claim_id']}({s['score']})" for s in similar),
                "insufficient", similar=similar,
            )

        variants = manifest["variants"]
        exploit_variants = [v for v in variants if v.get("negative") is not True]
        control_variants = [v for v in variants if v.get("negative") is True]
        runs = []
        for variant in exploit_variants + control_variants:
            try:
                outcome = self.sandbox.run_variant(claim, manifest, variant, agent_id="triager")
            except Exception as exc:  # noqa: BLE001
                runs.append({
                    "variant_id": variant.get("id"), "negative": bool(variant.get("negative")),
                    "run_id": None, "clean_snapshot": True, "success": False,
                    "control_clean": False, "error": f"{type(exc).__name__}: {exc}",
                    "timed_out": False, "isolation": self.sandbox.backend,
                    "simulated": self.sandbox.dry_run,
                })
                continue
            expected = variant.get("expected") or {}
            if variant.get("negative") is True:
                observable = expected.get("value", "")
                clean = not self.sandbox.observable_present(
                    outcome, observable, ignore=(manifest.get("files") or {}).keys(),
                )
                success = clean
            else:
                clean = True
                success = self._expected_met(outcome, expected)
            runs.append({
                "variant_id": variant.get("id"), "negative": bool(variant.get("negative")),
                "run_id": outcome.run_id, "clean_snapshot": outcome.clean_start,
                "success": success, "control_clean": clean,
                "exit_code": outcome.exit_code, "timed_out": outcome.timed_out,
                "error": outcome.error, "isolation": outcome.isolation_level,
                "simulated": outcome.simulated, "stdout_sha256": sha256_text(outcome.stdout),
                "log_dir": str(Path(outcome.workspace).parent),
            })

        exploit_runs = [r for r in runs if not r["negative"]]
        controls = [r for r in runs if r["negative"]]
        control = controls[0] if controls else None
        successes = [r for r in exploit_runs if r["success"] is True]
        errors = [r for r in runs if r.get("error") or r.get("timed_out")]
        control_dirty = control is None or control.get("control_clean") is not True

        if control_dirty:
            return self._unclear(
                claim,
                "negative control produced the observable; this is a harness false positive, not a finding",
                "unclear", runs=runs,
            )
        if successes:
            if len({r["variant_id"] for r in successes}) < MIN_DISTINCT_VARIANTS:
                return self._unclear(
                    claim,
                    f"only {len(successes)} of {MIN_DISTINCT_VARIANTS} exploit variants reproduced; "
                    "the three-run rule requires every distinct variant to succeed",
                    "insufficient",
                    runs=runs,
                )
            record = {
                "claim_id": claim_id, "actor": "triager", "verdict": "confirmed",
                "poc_manifest_sha256": manifest_hash,
                "runs": runs, "severity": severity,
                "justification": justification,
                "trigger_preconditions": trigger_preconditions,
                "exploit_path": exploit_path,
                "root_cause": root_cause,
                "root_cause_fix": root_cause_fix,
                "impact": impact,
                "similar_rejections": similar,
                "similarity_review": similarity_review,
                "tested_by": tested_by or self._tested_by(runs),
                "poc_summary": f"{len(exploit_runs)} variants, {NEGATIVE_CONTROLS} control, "
                                f"{len(successes)} succeeded",
            }
            try:
                stored = self.store.triage(record)
            except Exception as exc:  # noqa: BLE001
                return self._unclear(claim, f"triager verdict refused by the store: {exc}", "unclear",
                                     runs=runs)
            return {"verdict": "confirmed", "claim": stored, "triage": record}

        if errors:
            return self._unclear(
                claim,
                "inconsistent run results (error/timeout); manual review required: "
                + "; ".join(f"{r['variant_id']}: {r.get('error')}" for r in errors),
                "unclear", runs=runs,
            )

        reason = "all exploit variants failed to produce the observable against a clean control"
        if claim.get("claim_type") == "chain_proposal":
            record = {
                "claim_id": claim_id, "actor": "triager", "verdict": "partial",
                "reason": reason, "runs": runs,
                "tested_by": tested_by or self._tested_by(runs),
                "poc_manifest_sha256": manifest_hash,
            }
            try:
                stored = self.store.triage(record)
            except Exception as exc:  # noqa: BLE001
                return self._unclear(claim, f"partial verdict refused: {exc}", "unclear", runs=runs)
            return {"verdict": "partial", "claim": stored, "triage": record}

        record = {
            "claim_id": claim_id, "actor": "triager", "verdict": "rejected",
            "rejection_code": "poc_failed", "rejection_reason": reason,
            "reason": reason,
            "runs": runs, "tested_by": tested_by or self._tested_by(runs),
            "why_failed": reason,
        }
        try:
            stored = self.store.triage(record)
        except Exception as exc:  # noqa: BLE001
            return self._unclear(claim, f"rejection refused: {exc}", "unclear", runs=runs)
        return {"verdict": "rejected", "claim": stored, "triage": record}

    def static_triage(self, claim_id: str, severity=None, justification=None,
                      static_argument=None, reviewed_refs=None, falsification=None,
                      trigger_preconditions=None, exploit_path=None, root_cause=None,
                      root_cause_fix=None, impact=None, reviewer_context=None,
                      boundary=None) -> dict:
        """Confirm a claim by source proof when the target cannot be executed.

        The record never reports runs. The store enforces that, plus the requirement
        that every cited line was re-read and that a falsification attempt is recorded.
        """
        claim = self.store.get(claim_id)
        if claim["status"] != "rebutted":
            raise TriagerError(
                f"{claim_id} is {claim['status']}; a static confirmation requires 'rebutted'"
            )
        record = {
            "claim_id": claim_id, "actor": "triager", "verdict": "static-confirmed",
            "track": "static", "execution": "none",
            "severity": severity, "justification": justification,
            "static_argument": static_argument,
            "reviewed_refs": list(reviewed_refs or []),
            "falsification": falsification,
            "trigger_preconditions": list(trigger_preconditions or []),
            "exploit_path": list(exploit_path or []),
            "root_cause": root_cause, "root_cause_fix": root_cause_fix,
            "impact": impact, "reviewer_context": reviewer_context, "boundary": boundary,
            "tested_by": "independent source re-read; nothing was executed",
        }
        stored = self.store.triage(record)
        return {"verdict": "static-confirmed", "claim": stored, "triage": record}

    def catalogue_theoretical(self, claim_id: str, confidence: float, reason: str) -> dict:
        if not self.verbosity.theoretical_catalog:
            raise TriagerError("theoretical cataloguing is disabled at this verbosity")
        claim = self.store.get(claim_id)
        if claim["status"] != "rebutted":
            raise TriagerError("theoretical cataloguing requires a survived challenge")
        record = {
            "claim_id": claim_id, "actor": "triager", "verdict": "theoretical",
            "confidence": float(confidence), "reason": reason,
            "verbosity_level": self.verbosity.level,
            "tested_by": "no executable PoC; catalogued as unconfirmed-theoretical",
            "why_not_finding": reason,
        }
        stored = self.store.triage(record)
        return {"verdict": "theoretical", "claim": stored, "triage": record}

    def send_back(self, claim_id: str, challenger: str, attack_type: str, argument: str,
                  basis: str) -> dict:
        return self.store.add_challenge(
            claim_id, challenger=challenger, attack_type=attack_type, argument=argument,
            basis=basis, actor="triager", max_rounds=self.verbosity.max_challenge_rounds,
        )

    # ------------------------------------------------------------------ checks
    def _expected_met(self, outcome, expected: dict) -> bool:
        if outcome.error or outcome.timed_out:
            return False
        kind = expected.get("kind")
        value = expected.get("value", "")
        if kind == "exit_zero":
            return outcome.exit_code == 0
        if kind == "stdout_contains":
            return value in (outcome.stdout or "")
        if kind == "stdout_regex":
            try:
                return re.search(value, outcome.stdout or "") is not None
            except re.error:
                return False
        if kind == "file_exists":
            return value in outcome.files and (Path(outcome.workspace) / value).exists()
        if kind == "file_sha256":
            if "=" not in value:
                return False
            rel, wanted = value.split("=", 1)
            path = Path(outcome.workspace) / rel
            if not path.exists():
                return False
            from .util import sha256_file
            return sha256_file(path) == wanted.strip()
        if kind == "json_field_equals":
            if "=" not in value:
                return False
            dotted, wanted = value.split("=", 1)
            try:
                data = json.loads(outcome.stdout or "")
            except json.JSONDecodeError:
                return False
            cur = data
            for part in dotted.split("."):
                if not isinstance(cur, dict) or part not in cur:
                    return False
                cur = cur[part]
            return str(cur) == wanted
        return False

    @staticmethod
    def _tested_by(runs) -> str:
        return "triager reran " + ", ".join(
            f"{r['variant_id']} ({'control' if r['negative'] else 'exploit'}, "
            f"{'clean' if r.get('clean_snapshot') else 'UNCLEAN'})"
            for r in runs
        )

    def _unclear(self, claim, reason: str, verdict: str, runs=None, similar=None) -> dict:
        record = {
            "claim_id": claim["id"], "actor": "triager", "verdict": verdict,
            "reason": reason, "runs": runs or [], "similar_rejections": similar or [],
            "tested_by": "triager did not confirm", "why_failed": reason,
        }
        self.store.triage(record)
        return {"verdict": verdict, "claim": self.store.get(claim["id"]), "triage": record}

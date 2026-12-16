"""Guardrail-bypass hypothesis generation (Intense+).

For every detected control, generate specific bypass hypotheses before attempting any. They are
ordinary unverified claims: they must survive rotation-based challenge and be rerun by the triager
before anything is confirmed. The generator cannot confirm its own output, and a hypothesis against a
live asset is catalogued but can never execute outside a sandbox.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from .util import utc_now, write_json

CATALOG = {
    "waf": [
        {"name": "encoding_normalisation", "attack_class": "injection_sql",
         "mech": "differing Unicode/percent encodings between the WAF and the origin parser",
         "doubt": "If the origin normalises the same way as the WAF, the encoded payload is rejected before it reaches the parser and this bypass fails."},
        {"name": "protocol_parser_diff", "attack_class": "injection_command",
         "mech": "request-smuggling-style disagreement over Content-Length/Transfer-Encoding framing",
         "doubt": "If the edge and origin share one HTTP parser, there is no framing differential and the smuggled prefix never becomes a second request."},
        {"name": "origin_allowlist", "attack_class": "ssrf",
         "mech": "reaching the origin through a permitted hostname or CDN that the WAF allowlists",
         "doubt": "If the origin validates the Host and source path independently of the WAF allowlist, the allowed front door still cannot reach the sink."},
        {"name": "method_override", "attack_class": "authz_bfla",
         "mech": "a method/override header that is filtered on one route but honoured on another",
         "doubt": "If every handler rejects override headers before dispatch, the alternate verb never selects the privileged action and the bypass fails."},
        {"name": "payload_type_confusion", "attack_class": "injection_template",
         "mech": "a JSON/XML/form content-type switch that reaches a different decoder than the one the WAF inspected",
         "doubt": "If the decoder is selected before the WAF and the WAF inspects the decoded structure, changing content-type does not create an uninspected path."},
        {"name": "path_normalisation", "attack_class": "authz_idor",
         "mech": "path traversal variants that the WAF normalises differently from the router",
         "doubt": "If the router normalises and authorises on the same canonical path the WAF saw, variant paths resolve to the same checked route."},
    ],
    "rate_limit": [
        {"name": "xff_spoof", "attack_class": "rate_limit",
         "mech": "a trusted X-Forwarded-For value that changes the bucket key",
         "doubt": "If the edge strips or signs forwarded headers and the limiter keys on the real peer, the spoofed value never changes the bucket."},
        {"name": "ipv6_rotation", "attack_class": "rate_limit",
         "mech": "rotating source addresses within an allowed IPv6 prefix",
         "doubt": "If the limiter aggregates at the prefix or account level, changing the interface identifier does not create a fresh budget."},
        {"name": "key_rotation", "attack_class": "authn_session",
         "mech": "many API keys or sessions that share one victim-controlled resource",
         "doubt": "If the limiter keys on the victim account/resource rather than the caller key, extra keys do not multiply attempts."},
        {"name": "concurrency_burst", "attack_class": "race_condition",
         "mech": "parallel in-flight requests that race the counter update",
         "doubt": "If the counter is incremented atomically before the protected action, concurrency does not overshoot the window."},
        {"name": "endpoint_variation", "attack_class": "business_logic",
         "mech": "equivalent endpoints (legacy, v2, batch) that share the action but not the limiter",
         "doubt": "If all variants call one shared guard before the state change, using a legacy route does not reset the budget."},
        {"name": "cache_key_variation", "attack_class": "dos",
         "mech": "query/cookie variations that create fresh cache and limiter keys for the same back-end work",
         "doubt": "If the limiter keys on the normalised operation rather than the raw URL, cosmetic variations do not create fresh capacity."},
    ],
    "reentrancy_guard": [
        {"name": "cross_contract_callback", "attack_class": "reentrancy",
         "mech": "a callback into a second contract whose state is read before the first contract's lock is visible",
         "doubt": "If every value-moving entry point shares the same lock and checks-effects-interactions, the cross-contract callback still sees a consistent state and cannot double-withdraw."},
        {"name": "read_only_reentrancy", "attack_class": "oracle_manipulation",
         "mech": "a view path that consumes a transiently inconsistent share price during a callback",
         "doubt": "If the view function does not read the in-flight accounting state, or the consumer uses a manipulation-resistant oracle, the transient price is not reachable."},
        {"name": "cross_function_interleave", "attack_class": "reentrancy",
         "mech": "two functions that update different accounting fields under one guard but can be interleaved",
         "doubt": "If both functions mutate the same invariant and the guard is held across the external call, interleaving them does not create a second claim on the same asset."},
        {"name": "delegatecall_context", "attack_class": "delegatecall",
         "mech": "delegatecall into code that reads the proxy's lock slot at a different storage offset",
         "doubt": "If the implementation is storage-layout-checked and reads the same lock slot, delegatecall cannot bypass the guard."},
        {"name": "callback_before_lock", "attack_class": "reentrancy",
         "mech": "an external call that occurs before the guard is acquired on one branch",
         "doubt": "If every external call is after the effect and under the guard, the early-callback branch does not exist and the hypothesis fails."},
        {"name": "multi_asset_accounting", "attack_class": "fee_extraction",
         "mech": "a shared guard that permits reentrancy across different assets whose totals are combined",
         "doubt": "If accounting is per-asset and the guard is per-asset, a callback in asset A cannot inflate the claim on asset B."},
    ],
    "oracle": [
        {"name": "staleness_acceptance", "attack_class": "oracle_manipulation",
         "mech": "a stale `updatedAt` that the consumer never checks, held across a price-sensitive action",
         "doubt": "If the consumer enforces a heartbeat and the fork manipulation crosses it, the stale answer reverts before it can be used."},
        {"name": "decimal_inversion", "attack_class": "oracle_manipulation",
         "mech": "a feed with different decimals or inverted base/quote that the consumer normalises wrong",
         "doubt": "If decimals and direction are read from the feed metadata in the same call, the scaling is correct and the value is not inverted."},
        {"name": "l2_sequencer_down", "attack_class": "oracle_manipulation",
         "mech": "sequencer downtime followed by a grace period in which a stale price is accepted",
         "doubt": "If the consumer checks the sequencer uptime feed and refuses during the grace window, downtime cannot be traded through."},
        {"name": "twap_window", "attack_class": "oracle_manipulation",
         "mech": "a short TWAP window that can be moved within one block or one bundle",
         "doubt": "If the window is longer than the attacker's controllable block span and the pool depth makes the move unprofitable, the TWAP cannot be bent enough."},
        {"name": "single_source", "attack_class": "oracle_manipulation",
         "mech": "a single feed with no fallback or deviation bound",
         "doubt": "If a circuit breaker or second source rejects the deviation, the manipulated single source is not authoritative."},
        {"name": "fallback_path", "attack_class": "oracle_manipulation",
         "mech": "a fallback oracle path that is cheaper to manipulate than the primary path",
         "doubt": "If the fallback is only reachable when the primary is stale and the stale path reverts, the attacker cannot choose the cheap oracle."},
    ],
    "authz_owner": [
        {"name": "uninitialized_owner", "attack_class": "uninitialized_impl",
         "mech": "an implementation or proxy whose owner/initializer is unset on a reachable path",
         "doubt": "If the deployment atomically initialises the implementation and the proxy, or the initializer is disabled in the implementation, there is no unset owner to claim."},
        {"name": "proxy_storage_collision", "attack_class": "proxy_storage",
         "mech": "a proxy slot that collides with an implementation variable controlling ownership",
         "doubt": "If the layout is namespaced or checked and the collision slot is never written, ownership cannot be redirected through the collision."},
        {"name": "delegatecall_msg_sender", "attack_class": "delegatecall",
         "mech": "a delegatecall path where the implementation's `msg.sender` check sees a different trusted caller",
         "doubt": "If the entry point is guarded in the proxy before delegatecall and the implementation re-checks the same caller, the context switch does not grant authority."},
        {"name": "two_step_frontrun", "attack_class": "access_control",
         "mech": "a pending ownership transfer that can be completed by a different caller",
         "doubt": "If the acceptance is bound to the nominated address and the nomination is not attacker-controlled, front-running the acceptance does nothing."},
        {"name": "capability_hijack", "attack_class": "object_capability",
         "mech": "a capability/authority object transferred to a path the attacker can consume",
         "doubt": "If the capability is linear, consumed on use, and never transferred to an attacker-reachable recipient, it cannot be hijacked."},
        {"name": "role_admin_misconfig", "attack_class": "privilege_escalation",
         "mech": "a role admin or default admin that can grant itself the protected role",
         "doubt": "If the role admin is a timelock/multisig and the default admin is renounced, no single actor can grant the role."},
    ],
    "jwt": [
        {"name": "alg_none_confusion", "attack_class": "authn_jwt",
         "mech": "algorithm confusion or `alg:none` accepted by a verifier that trusts the header",
         "doubt": "If the verifier pins the algorithm and rejects `none` before key selection, the header cannot choose the verification mode."},
        {"name": "kid_injection", "attack_class": "authn_jwt",
         "mech": "a `kid` that selects an attacker-influenced key path or SQL lookup",
         "doubt": "If `kid` is matched against a fixed key set and never used in a path/query, injecting it cannot choose the key."},
        {"name": "weak_secret", "attack_class": "weak_randomness",
         "mech": "an HMAC secret with low entropy that can be recovered offline",
         "doubt": "If the secret is high-entropy and rotated, offline recovery is infeasible within the engagement budget and the forged token is not accepted."},
        {"name": "expiry_ignored", "attack_class": "authn_jwt",
         "mech": "an expired token accepted because `exp`/`nbf` are not enforced on one path",
         "doubt": "If every verification path checks expiry with the same library settings, the old token is rejected before claims are trusted."},
        {"name": "jku_x5u_ssrf", "attack_class": "ssrf",
         "mech": "a remote key URL (`jku`/`x5u`) fetched without an allowlist",
         "doubt": "If remote key URLs are pinned or disabled and the verifier only uses a local JWKS, the attacker cannot inject a signing key."},
        {"name": "audience_issuer", "attack_class": "authn_jwt",
         "mech": "a token minted for another audience/issuer that the target accepts",
         "doubt": "If audience and issuer are checked against the target's own values, a token from a sibling service is rejected."},
    ],
    "input_validation": [
        {"name": "unicode_normalisation", "attack_class": "xss",
         "mech": "Unicode normalisation after validation that turns an accepted character into a sink",
         "doubt": "If validation and output encoding run on the same normalised representation, the transformed character is still escaped."},
        {"name": "parser_differential", "attack_class": "injection_sql",
         "mech": "a validator and a downstream parser that disagree about duplicate keys/quoting",
         "doubt": "If the validator parses with the same library and configuration as the sink, there is no differential to cross."},
        {"name": "type_coercion", "attack_class": "mass_assignment",
         "mech": "a type-coerced field (array/object/string) that changes which branch consumes it",
         "doubt": "If the sink rejects non-scalar types and the schema is enforced before assignment, the coerced value cannot change the branch."},
        {"name": "encoded_traversal", "attack_class": "path_traversal",
         "mech": "double-encoded traversal that is decoded only at the filesystem boundary",
         "doubt": "If the path is canonicalised and confined to a root after a single decode, the double-encoded sequence resolves inside that root."},
        {"name": "null_byte", "attack_class": "injection_command",
         "mech": "a NUL or line terminator that truncates validation but not execution",
         "doubt": "If the execution API rejects NULs and the validator passes the same bytes to it, truncation cannot differ."},
        {"name": "client_side_only", "attack_class": "xss",
         "mech": "validation performed only in the client while the API accepts the raw value",
         "doubt": "If the server repeats the validation independently, bypassing the client does not reach an unvalidated sink."},
    ],
    "signature_check": [
        {"name": "cross_domain_replay", "attack_class": "signature",
         "mech": "a signature valid on another chain/contract because the domain separator is absent",
         "doubt": "If the digest binds chain id, verifying contract and an unused nonce, replay elsewhere recovers a different digest and fails."},
        {"name": "malleability", "attack_class": "signature",
         "mech": "ECDSA high-s/low-s variants accepted as distinct authorisations",
         "doubt": "If the verifier enforces low-s and a used-nonce set, the malleated twin is rejected or already spent."},
        {"name": "missing_nonce", "attack_class": "replay",
         "mech": "an authorisation without a nonce or expiry that can be submitted twice",
         "doubt": "If the effect is idempotent or the nonce is consumed before the effect, replaying the same authorisation does not repeat the value transfer."},
        {"name": "zero_recovery", "attack_class": "signature",
         "mech": "an invalid signature whose recovery yields the zero address, which an unset owner accepts",
         "doubt": "If the recovered signer is checked against a non-zero owner and the owner is initialised, zero-recovery cannot satisfy the check."},
        {"name": "chain_id_omission", "attack_class": "signature",
         "mech": "a signed payload that omits chain id and is replayed on a fork",
         "doubt": "If the digest includes chain id and the fork's id differs, the replay signature is invalid on the fork."},
    ],
    "access_control": [
        {"name": "missing_modifier_path", "attack_class": "access_control",
         "mech": "a second entry point to the same state change that lacks the guard",
         "doubt": "If every path funnels through one internal function that enforces the guard, the alternate entry point still cannot mutate the state."},
        {"name": "tx_origin", "attack_class": "access_control",
         "mech": "an authorisation that trusts `tx.origin` and can be routed through a malicious intermediary",
         "doubt": "If the check uses `msg.sender` or the intermediary cannot be induced to call the target, the origin-based path is not reachable."},
        {"name": "initializer_frontrun", "attack_class": "uninitialized_impl",
         "mech": "an initializer that can be called by anyone before the intended deployment transaction",
         "doubt": "If the deployment atomically initialises in the constructor or the initializer is disabled in the implementation, the front-run window does not exist."},
        {"name": "role_admin_path", "attack_class": "privilege_escalation",
         "mech": "a role admin that can grant the protected role without the intended two-step control",
         "doubt": "If the role admin is a timelock and granting is delayed/observable, the immediate escalation path is blocked."},
        {"name": "read_only_bypass", "attack_class": "authz_idor",
         "mech": "a read endpoint that exposes the object without the write path's ownership check",
         "doubt": "If both read and write share an ownership predicate and the read is tenant-scoped, the object id alone does not expose another tenant."},
        {"name": "batch_path", "attack_class": "authz_bfla",
         "mech": "a batch/GraphQL path that authorises the request but not each object",
         "doubt": "If the batch resolver authorises every element independently, one unauthorised element is rejected rather than silently returned."},
    ],
    "circuit_breaker": [
        {"name": "rounding_threshold", "attack_class": "business_logic",
         "mech": "a threshold comparison that can be crossed by rounding or a tiny second operation",
         "doubt": "If the threshold uses the same units/precision and checks the post-operation state, rounding cannot place the system on the wrong side."},
        {"name": "cooldown_second_path", "attack_class": "business_logic",
         "mech": "a second operation that resets or bypasses the cooldown timer",
         "doubt": "If the cooldown is keyed to the account and not reset by the second path, the timer still gates the next action."},
        {"name": "pause_stale_state", "attack_class": "oracle_manipulation",
         "mech": "a pause that freezes the breaker while the underlying price keeps moving",
         "doubt": "If unpause revalidates the price and the breaker is not used for accounting while paused, the frozen state cannot be traded against."},
        {"name": "governance_override", "attack_class": "governance",
         "mech": "a privileged path that can disable or raise the breaker without the normal delay",
         "doubt": "If the override is timelocked and requires the same multisig, it is a governance feature, not an attacker-reachable bypass."},
    ],
    "client_validation": [
        {"name": "direct_api_call", "attack_class": "mass_assignment",
         "mech": "calling the API directly with fields the client UI never sends",
         "doubt": "If the server schema allowlists writable fields and rejects unknown/privileged ones, the direct call cannot set them."},
        {"name": "dom_clobbering", "attack_class": "xss",
         "mech": "DOM clobbering that changes the value the client-side check reads",
         "doubt": "If the security decision is repeated server-side and the client value is not trusted, clobbering only changes cosmetic behaviour."},
        {"name": "js_signing_material", "attack_class": "secrets_exposure",
         "mech": "signing/authorisation material shipped in the client bundle",
         "doubt": "If the bundle contains only a public identifier and the server holds the secret, extracting the client value does not grant authority."},
    ],
    "network_control": [
        {"name": "service_mesh_bypass", "attack_class": "ssrf",
         "mech": "reaching a back-end by an address the mesh policy does not classify as external",
         "doubt": "If the mesh enforces identity-based policy at the destination regardless of source address, address selection does not bypass it."},
        {"name": "dns_rebinding", "attack_class": "ssrf",
         "mech": "a hostname that resolves to an allowed address at validation and an internal address at fetch",
         "doubt": "If the fetcher pins the resolved IP and revalidates after connect, the rebind never reaches the internal address."},
        {"name": "metadata_path", "attack_class": "cloud_metadata",
         "mech": "an allowed egress path or proxy that can reach the cloud metadata endpoint",
         "doubt": "If the workload blocks link-local metadata and requires IMDSv2 tokens bound to the pod, the proxied request cannot retrieve credentials."},
    ],
    "other": [
        {"name": "assumption_mismatch", "attack_class": "business_logic",
         "mech": "a control that assumes one caller/order/asset and is used in a second context",
         "doubt": "If the second context enforces the same assumption before the control, the mismatch is not reachable."},
    ],
}


class GuardrailEngine:
    def __init__(self, store, roles, verbosity):
        self.store = store
        self.roles = roles
        self.verbosity = verbosity
        self.role = roles.get("system.guardrails")
        self.path = Path(store.root) / "guardrail_bypass_hypotheses.json"

    def generate(self) -> dict:
        controls = [c for c in self.store.all()
                    if c.get("claim_type") == "control_observation" and c["status"] != "rejected"]
        if not self.verbosity.guardrail_bypass:
            report = {"enabled": False, "controls": len(controls), "generated": [],
                      "reason": "standard verbosity"}
            self._write(report)
            return report
        existing = {
            (c.get("control_id"), (c.get("meta") or {}).get("bypass_class"))
            for c in self.store.all() if c.get("origin") == "guardrail_bypass"
        }
        generated = []
        uncovered = []
        count = self.verbosity.bypasses_per_control
        for control in controls:
            kind = (control.get("control") or {}).get("kind", "other")
            catalog = CATALOG.get(kind)
            if not catalog:
                uncovered.append({"control_id": control["id"], "kind": kind,
                                  "reason": "no bypass catalogue for this control kind"})
                continue
            start = int(hashlib.sha256(control["id"].encode()).hexdigest()[:4], 16) % len(catalog)
            ordered = catalog[start:] + catalog[:start]
            made = 0
            for item in ordered:
                if made >= count:
                    break
                key = (control["id"], item["name"])
                if key in existing:
                    continue
                claim = self._claim(control, kind, item)
                try:
                    stored = self.store.submit(claim, role=self.role)
                except Exception as exc:  # noqa: BLE001
                    uncovered.append({"control_id": control["id"], "bypass_class": item["name"],
                                      "reason": f"refused by store: {exc}"})
                    continue
                generated.append({"control_id": control["id"], "claim_id": stored["id"],
                                  "bypass_class": item["name"], "attack_class": item["attack_class"],
                                  "status": stored["status"]})
                made += 1
            if made == 0:
                uncovered.append({"control_id": control["id"], "kind": kind,
                                  "reason": "all catalogue entries already proposed"})
        report = {
            "enabled": True, "at": utc_now(), "controls": len(controls),
            "bypasses_per_control": count, "generated": generated, "uncovered": uncovered,
            "note": "Every generated item is an unverified claim; none is a finding.",
        }
        self._write(report)
        return report

    def _claim(self, control, kind, item):
        component = control.get("target_component", "unknown component")
        hypothesis = (
            f"The {kind} control at {component} is bypassable through {item['name']}: "
            f"{item['mech']}, allowing {item['attack_class']} against the protected path."
        )
        self_doubt = (
            f"{item['doubt']} If that guard is present on the only reachable path, the "
            f"{item['name']} bypass never reaches the protected action and this hypothesis fails."
        )
        return {
            "target_component": f"{component}|bypass:{item['name']}",
            "asset_id": control.get("asset_id"),
            "claim_type": "vulnerability",
            "attack_class": item["attack_class"],
            "origin": "guardrail_bypass",
            "control_id": control["id"],
            "hypothesis": hypothesis,
            "evidence": [{"kind": "claim", "ref": control["id"],
                          "note": f"detected {kind} control"}],
            "self_doubt": self_doubt,
            "produced_by": "system.guardrails",
            "technique": item["name"],
            "execution_constraint": "sandbox-only",
            "meta": {
                "control_kind": kind,
                "bypass_class": item["name"],
                "control_enforcement": (control.get("control") or {}).get("enforcement"),
                "auto_generated": True,
            },
        }

    def _write(self, report):
        write_json(self.path, report)

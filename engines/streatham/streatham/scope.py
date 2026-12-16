"""The fixed scope and authorization gate.

This is the floor. It is built once at preflight from the engagement's `scope` and
`authorization` sections, frozen, and consulted by the orchestrator, the sandbox manager and the
triager. No agent-authored claim, challenge, adjustment or verbosity setting can mutate it.

Rules encoded here, not merely documented:

* only assets listed with `in_scope: true` are usable;
* an explicit deny wins;
* live/production execution is impossible — passive GET/HEAD against an exactly named host is the
  only live interaction, and only when the rules of engagement allow it;
* PoCs only run on assets with a fork, local instance, disposable container or (dry-run) null mode;
* a human-signed scope hash must match the scope actually loaded, unless the engagement is a
  clearly marked synthetic dry run.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from .errors import ScopeError
from .util import canonical_json, utc_now

ASSET_KINDS = {"web2", "evm", "move", "rust", "infra", "source"}
ASSET_MODES = {"container", "fork", "local", "passive", "null"}
EXECUTABLE_MODES = {"container", "fork", "local", "null"}
PURPOSES = {"poc", "build", "fuzz", "formal", "recon", "setup"}

_DEFAULT_PURPOSES = {
    "container": ["poc", "build", "fuzz", "formal", "setup"],
    "fork": ["poc", "build", "fuzz", "formal", "setup"],
    "local": ["poc", "build", "fuzz", "formal", "setup"],
    "null": ["poc", "build", "fuzz", "formal", "recon", "setup"],
    "passive": ["recon"],
}

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,64}$")
_HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:[0-9]{1,5})?$")


@dataclass(frozen=True)
class Asset:
    id: str
    kind: str
    mode: str
    hosts: tuple
    allowed_purposes: tuple
    description: str
    sandbox: dict = field(default_factory=dict)
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "kind": self.kind, "mode": self.mode, "hosts": list(self.hosts),
            "allowed_purposes": list(self.allowed_purposes), "description": self.description,
            "sandbox": self.sandbox, "meta": self.meta,
        }


@dataclass(frozen=True)
class ScopeGuard:
    engagement_id: str
    assets: tuple
    denied: tuple
    live_interaction: str
    passive_recon_allowed: bool
    dry_run: bool
    authorization: dict
    digest: str
    loaded_at: str

    # ------------------------------------------------------------------ lookups
    def asset(self, asset_id: str) -> Asset:
        for a in self.assets:
            if a.id == asset_id:
                return a
        raise ScopeError(f"asset '{asset_id}' is not in the signed in-scope asset list")

    def _is_denied(self, asset: Asset) -> bool:
        for needle in self.denied:
            if needle == asset.id or needle in asset.hosts:
                return True
        return False

    # ------------------------------------------------------------------ decisions
    def require_asset(self, asset_id: str, purpose: str | None = None) -> Asset:
        asset = self.asset(asset_id)
        if self._is_denied(asset):
            raise ScopeError(f"asset '{asset_id}' is explicitly out of scope")
        if purpose is not None:
            if purpose not in PURPOSES:
                raise ScopeError(f"unknown sandbox purpose '{purpose}'")
            if purpose not in asset.allowed_purposes:
                raise ScopeError(f"asset '{asset_id}' may not be used for purpose '{purpose}'")
        return asset

    def require_sandbox(self, asset_id: str, purpose: str = "poc") -> Asset:
        asset = self.require_asset(asset_id, purpose)
        if asset.mode == "passive":
            raise ScopeError(
                f"asset '{asset_id}' is passive/live; execution is refused. A fork, local instance "
                "or disposable container must be a separately scoped asset."
            )
        if asset.mode not in EXECUTABLE_MODES:
            raise ScopeError(f"asset '{asset_id}' mode '{asset.mode}' cannot execute")
        if asset.mode == "null" and not self.dry_run:
            raise ScopeError("the null sandbox is dry-run only")
        if purpose == "poc" and asset.mode == "passive":
            raise ScopeError("PoC execution against a live asset is forbidden")
        return asset

    def require_recon(self, asset_id: str, method: str, url: str) -> Asset:
        asset = self.require_asset(asset_id, "recon")
        if asset.mode != "passive":
            raise ScopeError(f"asset '{asset_id}' is not a passive recon asset")
        if not self.passive_recon_allowed or self.live_interaction != "passive":
            raise ScopeError("rules of engagement do not permit passive recon against live endpoints")
        if method not in {"GET", "HEAD"}:
            raise ScopeError("live interaction is limited to passive GET/HEAD")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            raise ScopeError("recon URL must be http(s)")
        if parsed.username or parsed.password:
            raise ScopeError("credentials in recon URLs are refused")
        host = (parsed.hostname or "").lower()
        if parsed.port:
            host = f"{host}:{parsed.port}"
        if host not in asset.hosts:
            raise ScopeError(
                f"host '{host}' is not exactly listed for asset '{asset_id}'. "
                "A hostname is not scope; no suffix or wildcard expansion."
            )
        if self._is_denied(asset):
            raise ScopeError(f"asset '{asset_id}' is explicitly out of scope")
        return asset

    def can_recon(self, asset_id: str) -> bool:
        try:
            asset = self.require_asset(asset_id, "recon")
            return asset.mode == "passive" and self.passive_recon_allowed
        except ScopeError:
            return False

    # ------------------------------------------------------------------ reporting
    def snapshot(self) -> dict:
        return {
            "engagement_id": self.engagement_id,
            "assets": [a.to_dict() for a in self.assets],
            "out_of_scope": list(self.denied),
            "live_interaction": self.live_interaction,
            "passive_recon_allowed": self.passive_recon_allowed,
            "dry_run": self.dry_run,
            "authorization": dict(self.authorization),
            "scope_sha256": self.digest,
            "loaded_at": self.loaded_at,
        }


def scope_payload(scope: dict) -> dict:
    """The exact bytes a human signs. Deliberately excludes prose/description fields."""
    assets = []
    for raw in scope.get("assets") or []:
        assets.append({
            "id": raw.get("id"),
            "kind": raw.get("kind"),
            "mode": raw.get("mode"),
            "hosts": sorted((raw.get("hosts") or [])),
            "allowed_purposes": sorted(raw.get("allowed_purposes") or _DEFAULT_PURPOSES.get(raw.get("mode"), [])),
            "sandbox": raw.get("sandbox") or {},
            "meta": raw.get("meta") or {},
        })
    return {
        "assets": sorted(assets, key=lambda a: str(a.get("id"))),
        "out_of_scope": sorted(scope.get("out_of_scope") or []),
        "live_interaction": scope.get("live_interaction", "none"),
    }


def compute_scope_digest(scope: dict) -> str:
    return hashlib.sha256(canonical_json(scope_payload(scope)).encode("utf-8")).hexdigest()


def load_guard(engagement: dict, dry_run: bool = False) -> ScopeGuard:
    engagement_id = str(engagement.get("id") or "").strip()
    if not engagement_id:
        raise ScopeError("engagement.id is required before any scope can be loaded")
    scope = engagement.get("scope")
    if not isinstance(scope, dict):
        raise ScopeError("scope section is missing")
    auth = engagement.get("authorization")
    if not isinstance(auth, dict):
        raise ScopeError("authorization section is missing; an unsigned engagement cannot run")
    if auth.get("authorized") is not True:
        raise ScopeError("authorization.authorized must be literally true")
    for field in ("reference", "signed_by", "signed_at"):
        if not isinstance(auth.get(field), str) or not auth[field].strip():
            raise ScopeError(f"authorization.{field} is required")

    digest = compute_scope_digest(scope)
    synthetic = bool(auth.get("synthetic")) and dry_run
    if synthetic:
        signed_digest = digest
    else:
        signed_digest = auth.get("scope_sha256")
        if signed_digest != digest:
            raise ScopeError(
                "authorization.scope_sha256 does not match the loaded scope; the signed scope and "
                "the running scope must be the same object"
            )
    if not dry_run and auth.get("synthetic"):
        raise ScopeError("synthetic authorization is dry-run only")

    live = scope.get("live_interaction", "none")
    if live not in {"none", "passive"}:
        raise ScopeError("scope.live_interaction must be 'none' or 'passive'")
    roe = scope.get("roe") or {}
    passive_ok = bool(roe.get("passive_recon_allowed"))
    if passive_ok and live != "passive":
        raise ScopeError("passive recon is allowed only when scope.live_interaction is 'passive'")
    if live == "passive" and not passive_ok:
        raise ScopeError("live_interaction=passive requires scope.roe.passive_recon_allowed=true")

    denied = tuple(str(x).strip().lower() for x in (scope.get("out_of_scope") or []) if str(x).strip())
    raw_assets = scope.get("assets")
    if not isinstance(raw_assets, list) or not raw_assets:
        raise ScopeError("scope.assets must be a non-empty list")
    assets = []
    seen = set()
    for i, raw in enumerate(raw_assets):
        if not isinstance(raw, dict):
            raise ScopeError(f"scope.assets[{i}] must be an object")
        aid = raw.get("id")
        if not isinstance(aid, str) or not _ID_RE.match(aid):
            raise ScopeError(f"scope.assets[{i}].id is not a valid slug")
        if aid in seen:
            raise ScopeError(f"duplicate asset id: {aid}")
        seen.add(aid)
        if raw.get("in_scope") is not True:
            raise ScopeError(f"asset '{aid}' is not marked in_scope:true; it is not usable")
        kind = raw.get("kind")
        mode = raw.get("mode")
        if kind not in ASSET_KINDS:
            raise ScopeError(f"asset '{aid}' kind must be one of {sorted(ASSET_KINDS)}")
        if mode not in ASSET_MODES:
            raise ScopeError(f"asset '{aid}' mode must be one of {sorted(ASSET_MODES)}")
        if raw.get("production") is True:
            raise ScopeError(f"asset '{aid}' is production; exploitation is forbidden")
        hosts = tuple(str(h).strip().lower() for h in (raw.get("hosts") or []))
        for host in hosts:
            if host in {"*", "0.0.0.0"} or "/" in host or "*" in host or "://" in host:
                raise ScopeError(f"asset '{aid}' host '{host}' is a wildcard/CIDR; list exact hosts")
            if not _HOST_RE.match(host):
                raise ScopeError(f"asset '{aid}' host '{host}' is not an exact hostname[:port]")
        if mode == "passive" and not hosts:
            raise ScopeError(f"passive asset '{aid}' must list the exact live hosts it may touch")
        purposes = raw.get("allowed_purposes")
        if purposes is None:
            purposes = _DEFAULT_PURPOSES[mode]
        if not isinstance(purposes, list) or not set(purposes).issubset(PURPOSES):
            raise ScopeError(f"asset '{aid}' allowed_purposes must be a subset of {sorted(PURPOSES)}")
        if mode == "passive" and set(purposes) - {"recon"}:
            raise ScopeError(f"passive asset '{aid}' may only be used for recon")
        assets.append(Asset(
            id=aid, kind=kind, mode=mode, hosts=hosts,
            allowed_purposes=tuple(sorted(set(purposes))),
            description=str(raw.get("description") or ""),
            sandbox=dict(raw.get("sandbox") or {}),
            meta=dict(raw.get("meta") or {}),
        ))

    return ScopeGuard(
        engagement_id=engagement_id,
        assets=tuple(assets),
        denied=denied,
        live_interaction=live,
        passive_recon_allowed=passive_ok,
        dry_run=dry_run,
        authorization=dict(auth),
        digest=digest,
        loaded_at=utc_now(),
    )

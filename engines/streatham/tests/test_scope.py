"""The scope floor: signed digest, exact hosts, no live execution."""

from __future__ import annotations

import copy
import unittest

from streatham.errors import ScopeError
from streatham.scope import compute_scope_digest, load_guard

from tests.helpers import engagement, scope


def passive_engagement() -> dict:
    eng = engagement()
    sc = scope()
    sc["assets"] = [
        {
            "id": "edge",
            "kind": "web2",
            "mode": "passive",
            "hosts": ["api.example.com"],
            "in_scope": True,
            "description": "live edge; passive GET/HEAD only",
            "allowed_purposes": ["recon"],
        },
        {
            "id": "lab",
            "kind": "web2",
            "mode": "container",
            "hosts": [],
            "in_scope": True,
            "description": "disposable lab instance",
        },
    ]
    sc["live_interaction"] = "passive"
    sc["roe"] = {"passive_recon_allowed": True}
    eng["scope"] = sc
    eng["authorization"]["scope_sha256"] = compute_scope_digest(sc)
    return eng


class ScopeDigestTests(unittest.TestCase):
    def test_digest_is_order_insensitive_for_assets_and_hosts(self):
        sc = scope()
        reordered = copy.deepcopy(sc)
        reordered["assets"] = list(reversed(reordered["assets"]))
        self.assertEqual(compute_scope_digest(sc), compute_scope_digest(reordered))

    def test_description_and_free_prose_are_not_signed(self):
        sc = scope()
        changed = copy.deepcopy(sc)
        changed["assets"][0]["description"] = "a different sentence"
        self.assertEqual(compute_scope_digest(sc), compute_scope_digest(changed))

    def test_signed_scope_mismatch_is_refused(self):
        eng = engagement()
        eng["scope"]["assets"][0]["hosts"] = ["other.example.com"]
        with self.assertRaises(ScopeError):
            load_guard(eng)

    def test_synthetic_authorization_is_dry_run_only(self):
        eng = engagement()
        eng["authorization"]["synthetic"] = True
        with self.assertRaises(ScopeError):
            load_guard(eng, dry_run=False)
        guard = load_guard(eng, dry_run=True)
        self.assertTrue(guard.dry_run)

    def test_unauthorized_engagement_is_refused(self):
        eng = engagement()
        eng["authorization"]["authorized"] = False
        with self.assertRaises(ScopeError):
            load_guard(eng)

    def test_production_assets_are_refused_at_load(self):
        eng = engagement()
        eng["scope"]["assets"][0]["production"] = True
        with self.assertRaises(ScopeError):
            load_guard(eng)

    def test_wildcard_hosts_are_refused(self):
        eng = engagement()
        eng["scope"]["assets"][0]["hosts"] = ["*.example.com"]
        eng["authorization"]["scope_sha256"] = compute_scope_digest(eng["scope"])
        with self.assertRaises(ScopeError):
            load_guard(eng)

    def test_asset_must_be_marked_in_scope(self):
        eng = engagement()
        eng["scope"]["assets"][0]["in_scope"] = False
        eng["authorization"]["scope_sha256"] = compute_scope_digest(eng["scope"])
        with self.assertRaises(ScopeError):
            load_guard(eng)


class ScopeDecisionTests(unittest.TestCase):
    def test_unknown_asset_is_refused(self):
        guard = load_guard(engagement())
        with self.assertRaises(ScopeError):
            guard.require_asset("not-listed")

    def test_explicit_deny_wins_over_in_scope(self):
        eng = engagement()
        eng["scope"]["out_of_scope"] = ["app"]
        eng["authorization"]["scope_sha256"] = compute_scope_digest(eng["scope"])
        guard = load_guard(eng)
        with self.assertRaises(ScopeError):
            guard.require_asset("app")

    def test_passive_assets_cannot_execute(self):
        guard = load_guard(passive_engagement())
        with self.assertRaises(ScopeError):
            guard.require_sandbox("edge", "poc")
        self.assertEqual(guard.require_sandbox("lab", "poc").id, "lab")

    def test_null_sandbox_is_dry_run_only(self):
        eng = engagement(dry_run=True)
        eng["scope"]["assets"][0]["mode"] = "null"
        eng["authorization"]["scope_sha256"] = compute_scope_digest(eng["scope"])
        with self.assertRaises(ScopeError):
            load_guard(eng, dry_run=False).require_sandbox("app", "poc")
        self.assertEqual(
            load_guard(eng, dry_run=True).require_sandbox("app", "poc").mode, "null"
        )

    def test_recon_is_exact_host_get_or_head_only(self):
        guard = load_guard(passive_engagement())
        self.assertEqual(
            guard.require_recon("edge", "GET", "https://api.example.com/status").id, "edge"
        )
        self.assertEqual(
            guard.require_recon("edge", "HEAD", "http://api.example.com/status").id, "edge"
        )
        for url in (
            "https://evil.api.example.com/status",     # suffix is not scope
            "https://api.example.com:8443/status",    # unlisted port is not scope
            "https://api.example.com@evil.test/x",    # userinfo hides the real host
            "ftp://api.example.com/status",           # only http(s) is allowed
        ):
            with self.subTest(url=url):
                with self.assertRaises(ScopeError):
                    guard.require_recon("edge", "GET", url)
        with self.assertRaises(ScopeError):
            guard.require_recon("edge", "POST", "https://api.example.com/status")

    def test_recon_is_refused_when_roe_disallows_it(self):
        eng = passive_engagement()
        eng["scope"]["live_interaction"] = "none"
        eng["scope"]["roe"] = {"passive_recon_allowed": False}
        eng["authorization"]["scope_sha256"] = compute_scope_digest(eng["scope"])
        guard = load_guard(eng)
        with self.assertRaises(ScopeError):
            guard.require_recon("edge", "GET", "https://api.example.com/status")

    def test_credentials_in_recon_url_are_refused(self):
        guard = load_guard(passive_engagement())
        with self.assertRaises(ScopeError):
            guard.require_recon("edge", "GET", "https://<URLCREDENTIALS:1>@api.example.com/status")


if __name__ == "__main__":
    unittest.main()

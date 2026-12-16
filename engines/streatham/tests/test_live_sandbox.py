"""Opt-in integration test: a real Docker confirmation, end to end.

The rest of the suite substitutes the sandbox runner or the null backend. This test does not:
it builds a signed local engagement, submits a claim with a frozen PoC, survives challenge and
rebuttal, and lets the triager run two exploit variants and a negative control in fresh
`node:24-slim` containers with no network. It needs Docker and that image, so it is skipped
unless `STREATHAM_LIVE_SANDBOX=1`.

    STREATHAM_LIVE_SANDBOX=1 python3 -m unittest tests.test_live_sandbox
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from streatham.orchestrator import Orchestrator
from streatham.scope import compute_scope_digest

from tests.helpers import REPO, authz_claim, engagement as base_engagement

IMAGE = "node:24-slim"
ENABLED = os.environ.get("STREATHAM_LIVE_SANDBOX") == "1"


def _docker_ready() -> tuple[bool, str]:
    if not shutil.which("docker"):
        return False, "docker binary absent"
    try:
        version = subprocess.run(
            ["docker", "version", "--format", "{{.Server.Version}}"],
            capture_output=True, text=True, timeout=30,
        )
        if version.returncode != 0:
            return False, "docker daemon unavailable"
        image = subprocess.run(
            ["docker", "image", "inspect", IMAGE], capture_output=True, text=True, timeout=30,
        )
        if image.returncode != 0:
            return False, f"{IMAGE} not present locally"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"docker check failed: {exc}"
    return True, "ready"


READY, REASON = _docker_ready()

SERVER_JS = """\
const http = require('http');
const orders = {1: {tenant: 'a', item: 'TENANT_A_DATA'}, 2: {tenant: 'b', item: 'TENANT_B_SECRET'}};
http.createServer((req, res) => {
  const url = new URL(req.url || '/', 'http://local');
  const parts = url.pathname.split('/').filter(Boolean);
  const id = parts[0] === 'orders' && parts[1] ? parts[1] : url.searchParams.get('order_id');
  const tenant = req.headers['x-tenant'];
  const order = orders[id];
  if (!tenant || !order) { res.writeHead(403); return res.end('denied'); }
  res.writeHead(200, {'content-type': 'application/json'});
  res.end(JSON.stringify({order_id: id, tenant_header: tenant, data: order.item}));
}).listen(3000, '127.0.0.1');
"""

POC_JS = """\
const http = require('http');
const id = process.argv[2] || '1';
const path = process.argv[3] === 'query' ? '/orders?order_id=' + id : '/orders/' + id;
const req = http.request({host: '127.0.0.1', port: 3000, path,
  headers: {'x-tenant': 'a'}}, res => {
  let body = '';
  res.on('data', c => body += c);
  res.on('end', () => { console.log(body); process.exit(0); });
});
req.on('error', e => { console.error(e.message); process.exit(3); });
req.end();
"""


def live_manifest() -> dict:
    return {
        "claim_id": "PENDING",
        "asset_id": "app",
        "files": {"server.js": SERVER_JS, "poc.js": POC_JS},
        "setup": [["bash", "-c", "node server.js >/tmp/server.log 2>&1 & sleep 1"]],
        "variants": [
            {"id": "path-id-swap", "steps": [["node", "poc.js", "2"]],
             "expected": {"kind": "stdout_contains", "value": "TENANT_B_SECRET"}},
            {"id": "query-id-swap", "steps": [["node", "poc.js", "2", "query"]],
             "expected": {"kind": "stdout_contains", "value": "TENANT_B_SECRET"}},
            {"id": "control-own-order", "negative": True,
             "steps": [["node", "poc.js", "1"]],
             "expected": {"kind": "no_observable", "value": "TENANT_B_SECRET"}},
        ],
    }


@unittest.skipUnless(ENABLED and READY, f"live sandbox disabled ({REASON})")
class LiveSandboxTests(unittest.TestCase):
    def test_real_container_confirmation(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        eng = base_engagement()
        eng["id"] = "live-smoke-001"
        asset = eng["scope"]["assets"][0]
        asset["sandbox"] = {"image": IMAGE, "start_command": ["sleep", "3600"]}
        eng["authorization"]["scope_sha256"] = compute_scope_digest(eng["scope"])
        eng["sandbox"].update({"backend": "docker", "default_image": IMAGE,
                               "allow_weaker_isolation": False})
        eng["sandbox"]["limits"]["timeout_s"] = 60
        StateRoot = Path(tmp.name) / "state"
        orch = Orchestrator(eng, home=REPO, state_root=StateRoot)
        self.assertTrue(orch.preflight()["ok"])

        stored = orch.store.submit(
            authz_claim(), role=orch.roles.get("web2.authz"), manifest=live_manifest(),
        )
        self.assertEqual(stored["status"], "unverified")
        cid = stored["id"]
        frozen = stored["flags"]["poc_manifest_sha256"]

        challenge = orch.store.add_challenge(
            cid, challenger="web2.api", attack_type="mitigation_exists",
            argument=(
                "The handler may bind the selected order to the authenticated tenant through a "
                "shared query helper; if that predicate runs before serialisation, the supplied "
                "identifier never crosses the tenant boundary and the claim is false."
            ),
            basis="read the orders lookup in server.js and found no tenant predicate",
        )
        orch.store.respond(
            challenge["id"], responder="web2.authz", outcome="rebut",
            argument=(
                "The handler indexes orders[id] directly and only checks that x-tenant is "
                "present, so a tenant A caller receives tenant B's TENANT_B_SECRET row."
            ),
        )

        manifest = orch.store.load_poc(cid)
        self.assertIsNotNone(manifest)
        result = orch.triager.triage(
            cid, manifest=manifest, severity="medium",
            justification=(
                "Both exploit variants returned tenant B's invoice from a tenant A session and "
                "the control returned only tenant A's own row, so the observable follows from "
                "the missing tenant predicate rather than from the harness."
            ),
            trigger_preconditions=["A valid tenant A session.", "An order id owned by tenant B."],
            exploit_path=["Start the service.", "Request /orders/2 as tenant A.",
                          "Observe TENANT_B_SECRET."],
            root_cause=(
                "The handler authenticates the caller but selects orders[id] without binding "
                "the row to the authenticated tenant."
            ),
            root_cause_fix="Select orders through a tenant-scoped query before serialisation.",
            impact={"summary": "A tenant can read another tenant's order data.",
                    "quantified": False},
            similarity_review="No prior rejections exist in this fresh engagement.",
        )
        self.assertEqual(result["verdict"], "confirmed")
        claim = orch.store.get(cid)
        self.assertEqual(claim["status"], "poc-confirmed")
        self.assertEqual(claim["severity"], "medium")
        self.assertEqual(claim["flags"]["poc_manifest_sha256"], frozen)
        receipt = orch.store.triage_records(cid)[-1]
        self.assertEqual(receipt["poc_manifest_sha256"], frozen)
        runs = receipt["runs"]
        self.assertEqual(len(runs), 3)
        self.assertTrue(all(run["isolation"] == "container" for run in runs))
        self.assertTrue(all(run["simulated"] is False for run in runs))
        self.assertTrue(all(run["clean_snapshot"] for run in runs))
        self.assertEqual(len([r for r in runs if r["success"] and not r["negative"]]), 2)
        control = [r for r in runs if r["negative"]]
        self.assertEqual(len(control), 1)
        self.assertTrue(control[0]["control_clean"])
        self.assertEqual(orch.store.verify()["claims"], 1)


if __name__ == "__main__":
    unittest.main()

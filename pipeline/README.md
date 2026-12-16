# audit-pipeline

The working pipeline from the Nexis engagement, generalised: route a target, run the
source audit (Pashov skills only for Solidity), turn findings into claims, force them
through adversarial challenge and triage, prove them in a sandbox, and package the
report, PoCs and submission write-ups.

```
bin/route.py              detect the stack and print the engine plan
bin/pashov_bundles.py     build the 12 Solidity-auditor bundles (exits 3 when not Solidity)
bin/package_engagement.py  zip report + submission + PoCs + manifests + specs + repro
templates/                claim, manifest, triage spec and submission report skeletons
sandboxes/                per-stack PoC container recipes (isolation fixed by Streatham)
pipeline.md               the full runbook, stage by stage
```

## Quickstart

```bash
python3 bin/route.py /path/to/target                  # stack + engines
python3 bin/pashov_bundles.py --source-dir /path/to/target/contracts --out work/
# ... run the audit, file claims in Streatham, challenge/rebut/triage ...
python3 bin/package_engagement.py --engagement ~/streatham/engagements/<name> \
    --out ~/<name>-report-and-pocs.zip
```

The Pashov stage is Solidity-only by construction: `pashov_bundles.py` refuses any
source tree without `.sol` files (exit code 3), and `route.py` prints
`pashov: skipped (not Solidity)` for Move, Rust/Solana, Go and web2 targets.

## Reads

- `~/PREDATOR.md` and `~/WEB3SHELL.md` for the hunting methodology (Web3 targets read both).
- `~/rouge-kali-oxjade` for the audit engine.
- `~/streatham` for the claim/challenge/triage lifecycle.
- `~/audit/pashov-skills` (Solidity only) for the 12-specialty source audit.

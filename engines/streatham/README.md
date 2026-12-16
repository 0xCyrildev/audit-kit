# Streatham

Adversarial multi-agent bug-bounty harness for web2, EVM/Solidity, Move (Sui/Aptos) and Rust
(Solana, CosmWasm, unsafe/FFI) targets. One orchestrator, one append-only claim store, rotated
adversarial challenge, and a triager that reruns every PoC itself before a finding exists.

Above the claim store sits a property-driven campaign. The engagement writes the security
property it defends, the harness enumerates it into four lenses (properties, failure modes, code
locations, spec statements), dispatches labeled batches of one to three items, and ticks coverage
only from a verified readback. The coordinator, not the auditor, records what was covered.

**Status:** pre-release. The full pipeline runs end-to-end in dry-run mode; the real Docker path
has been exercised once against a disposable local container, not yet against a live program
engagement.

The hard rules:

- Only assets named in the frozen, signed scope are touched. A hostname or a link is not scope.
- No exploitation against live or production systems. PoCs run in an isolated sandbox.
- A claim does not become a finding until the triager reruns it from a clean snapshot, gets two
  distinct exploit variants and a clean negative control, and records the runs.
- Verbosity changes depth and breadth only. It is not wired to the scope gate.
- Budgets are measured by the harness. An agent cannot report its own usage.
- Every claim carries a falsifiable `self_doubt`, or it is rejected before review.

## Quick start

No dependencies beyond Python 3.10+ and the standard library. Docker is required only for real
sandboxed PoCs; dry runs execute nothing.

```sh
python3 -m unittest discover -s tests          # the whole suite
python3 -m streatham dryrun \
  --scenario config/scenarios/dryrun_web2.json \
  --out /tmp/streatham-dryrun                   # full synthetic pipeline
```

A live engagement starts from a template:

```sh
python3 -m streatham init engagements/demo --id demo --program demo
python3 -m streatham sign-scope --engagement engagements/demo/engagement.json
# put that digest in authorization.scope_sha256, review the scope by hand, then:
python3 -m streatham preflight --engagement engagements/demo/engagement.json
```

`python3 -m streatham --help` lists every command. Each is a thin wrapper over the same objects the
orchestrator uses; no gate is reimplemented in the CLI.

## Property-driven campaign

The campaign is optional for a guided engagement, and it is what makes an autonomous one honest:
every dispatch names the property it audits, and an open item is never reported as clean.

```sh
E=engagements/demo/engagement.json

# Write the boundary, or derive one from the signed assets and review it.
python3 -m streatham property --engagement E init --statement "..."
python3 -m streatham property --engagement E init --auto

# Fill the four lenses, then inspect what is open.
python3 -m streatham enumerate --engagement E --list property
python3 -m streatham enumerate --engagement E --list failure_mode
python3 -m streatham enumerate --engagement E --list code_location
python3 -m streatham enumerate --engagement E --list spec_statement
python3 -m streatham coverage --engagement E --batch

# Dry run prints the labeled prompt. --run launches one agent and ticks only a verified readback.
python3 -m streatham hunt --engagement E --role web2.authz --agent opencode --run

# Move the claims it filed through the adversarial edge: challenge, then the author's answer.
python3 -m streatham escalate --engagement E --agent opencode --plan
python3 -m streatham escalate --engagement E --agent opencode --run
python3 -m streatham blindspots --engagement E
python3 -m streatham sweep --engagement E --pattern 'db\.get\(' --claim C-0001 --apply
```

`hunt` stops when the lists are covered, the dispatch cap or budget is reached, or the auditor
keeps deferring. A deferral leaves the item open; it is not a pass. `blindspots` writes a report
of unenumerated files, unclaimed assets, cold modules and unsupported attack classes, and its
`--apply` adds list items rather than silently widening scope.

## Layout

| Path | What lives there |
|---|---|
| `streatham/store.py` | Append-only event store; all legal status transitions |
| `streatham/scope.py` | Frozen scope, authorization and the recon/sandbox gate |
| `streatham/triager.py` | Clean reruns, three-run rule, defaults to no |
| `streatham/orchestrator.py` | Preflight, budgets, passes, engine sequencing |
| `streatham/knowledge.py` | Vendored corpus parser, role slices, coverage ledger |
| `streatham/properties.py` | Property paragraph, four append-only lenses, granularity floors |
| `streatham/enumerate.py` | Deterministic enumerators from the corpus, the surface and target docs |
| `streatham/coverage.py` | Per-item ledger, labeled batches, readback verification |
| `streatham/escalate.py` | Challenge a claim, then dispatch its author's answer |
| `streatham/campaign.py` | The coordinator loop: enumerate, dispatch, read back, tick, stop |
| `streatham/blindspot.py` | Measures what the campaign is not looking at |
| `streatham/variants.py` | Post-finding construct sweep, calibrated against the known site |
| `streatham/planner.py` | Read-only next-action plan from store state |
| `streatham/cli.py` | Subcommands over those objects |
| `roles/` | 22 role configs (19 analysts + correlation, guardrails, triager) |
| `knowledge/` | Vendored checklists, vectors, references, tool catalog (attribution inside) |
| `config/scenarios/` | Dry-run scenarios |
| `tests/` | Stdlib `unittest` suite |

`engagements/*` is runtime state and is gitignored. Long-form design and the gate tables are in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

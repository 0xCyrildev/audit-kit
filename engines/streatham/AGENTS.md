# Streatham — project memory

Adversarial multi-agent bug-bounty harness. Web2, EVM/Solidity, Move (Sui/Aptos) and Rust
(Solana, CosmWasm, unsafe/FFI). Private remote: `0xCyrildev/streatham`, branch `master`.

## Invariants (do not weaken)

- Scope is frozen at load and signed via `authorization.scope_sha256`; verbosity must never be
  consulted by the scope gate. `tests/test_verbosity.py` asserts identical decisions at every level.
- No exploitation against live/production; `null` and `process` sandboxes cannot confirm findings.
  Confirmation requires container isolation.
- `self_doubt` is mandatory, specific and falsifiable; generic doubt is auto-rejected.
- Agents never write reserved fields (`status`, `severity`, ids, triage fields). State is an
  append-only projection; `ClaimStore.verify()` must pass after every change.
- Confirmation = 2 distinct exploit variants + 1 clean negative control, rerun by the triager from
  clean snapshots. The PoC manifest hash is frozen at attach time.
- A finding cannot skip `rebutted`: `unverified → challenged → rebutted → poc-confirmed`.
- Two confirmation tracks that never merge: `poc-confirmed` (executed, three-run rule) and
  `statically-confirmed` (source proof for engagements where the target cannot be run: no runs,
  every cited line re-read, a recorded falsification attempt). The report keeps them apart.
- Budgets are measured (`orchestrator`/`runner`/`sandbox`/`system`); self-reported charges are
  refused. Adjustment gate blocks a repeat pattern until a concrete change is logged.

## State

- Full pipeline green: `python3 -m unittest discover -s tests` → 329 tests OK (one skipped),
  including the web2/EVM/Move/Rust domain schema, role-mandate checks, the knowledge
  corpus/planner tests and the property/campaign modules. The skip is the opt-in Docker
  integration test below.
- Property-driven campaign above the claim pipeline: `property.md` + `items.jsonl` (four lenses),
  labeled coverage batches whose ticks come only from a verified readback, a campaign loop,
  blindspot measurement and construct sweeps. Method adapted from fourfold; provenance in
  `knowledge/ATTRIBUTION.md`. `coverage.py` is the coordinator ledger, never the auditor's claim.
- Dry run completes: 14 claims, 8 confirmed, 1 partial chain, 3 rejected, 1 theoretical.
- Real Docker path exercised once, 2026-12-14: a disposable `node:24-slim` container
  (`--network none`) went submit with a frozen manifest → challenge → rebut → triage with two
  real exploit variants and a clean negative control; confirmed medium, `verify()` clean.
  Findings from that run are fixed: store/sandbox allowlists now match, manifest validation
  precedes the create event, and the triager no longer scans its own input files for the
  observable. No external program engagement has been run yet.
- CLI commands are thin wrappers over orchestrator objects; gates live in modules, never in `cli.py`.
- `engagements/*` is runtime state, gitignored. `~/hunt` is reference only, never modified.
- The agent skill is `skill/streatham/SKILL.md` (canonical). It is symlinked into
  `~/.config/opencode/skills/streatham`, `~/.qoder/skills/streatham` and
  `~/.claude/skills/streatham`, with a Codex prompt at `~/.codex/prompts/streatham.md`.
  Install commands: `skill/README.md`. Symlink, never copy.
- `knowledge/` vendors Rogue Kali's auditor corpus (Apache-2.0 repo, MIT auditor skill) plus its
  51-tool registry. Provenance, commit and local changes: `knowledge/ATTRIBUTION.md`. It is data:
  the tool catalog is never executed and a checklist item is never a finding. The corpus digest is
  recorded at preflight and in the report.

## Commands

```sh
python3 -m unittest discover -s tests
STREATHAM_LIVE_SANDBOX=1 python3 -m unittest tests.test_live_sandbox  # needs docker + node:24-slim
python3 -m compileall -q streatham
python3 -m streatham dryrun --scenario config/scenarios/dryrun_web2.json \
  --out /tmp/opencode/streatham-dryrun-$(date +%s)
python3 -m streatham --help
```

`status`/`preflight` need an engagement object, not a scenario: the scenario nests it under
`engagement`. Extract it or use `dryrun` for scenarios.

## Traps

- `--out`/state dir with an existing non-empty `claims.jsonl` is refused by design; use a fresh dir.
- `pass` is a Python keyword: in tests use `**{"pass": 2}` for claim fields.
- Importing `tests.*` requires running from the repo root; `tests/__init__.py` makes it a package.
- `report.md` must keep the SIMULATED banner for dry runs and the mandatory rejected section.
- The `/tmp` tmpfs is small; prefer `/tmp/opencode`, check `df -h /tmp` before large runs.

## Layout

`streatham/store.py` (event store, legal edges) · `streatham/scope.py` (frozen gate) ·
`streatham/triager.py` (three-run rule) · `streatham/orchestrator.py` (passes, budgets, engines) ·
`streatham/sandbox.py` (Docker/process/null) · `streatham/adjustments.py` · `streatham/chains.py` ·
`streatham/knowledge.py` (corpus slices, coverage ledger) · `streatham/planner.py` (read-only
next-action plan) · `streatham/executor.py` (dispatch briefs to agent CLIs) · `streatham/properties.py` (property tree, lenses, floors) · `streatham/enumerate.py` · `streatham/coverage.py` (readback-verified ticks) · `streatham/campaign.py` (the loop) · `streatham/blindspot.py` · `streatham/variants.py` · `streatham/escalate.py` (challenge, then the author's answer) · `streatham/integrity.py` (whole-engagement consistency) · `streatham/graph.py` (engagement graph projection) · `streatham/parsers/` (tool-output parsers) · `streatham/surface.py` (target inventory and cited-file coverage) ·
`streatham/codegraph/` (call graph, sinks, taint) · `streatham/cveintel/` (offline-safe CVE enrichment) · `streatham/dashboard/` (loopback viewer) · `streatham/confirmers.py` (confirmation plans, never execution) ·
`streatham/report.py` · `roles/` (22 configs) · `knowledge/` (vendored corpus) ·
`skill/streatham/` (agent skill) · `config/scenarios/` · `tests/`.

Design detail: `docs/ARCHITECTURE.md`. Keep `README.md` about one screen.

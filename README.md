# audit-kit

**A complete, agent-driven security audit toolchain in one directory.**

Give it a target and it takes the engagement from routing to a packaged result:
it detects the stack, inventories the surface, prepares the audit bundles, stages
formal verification and differential testing, and writes a report plus a zip.

**Invoke it anytime with the `audit-kit` skill** — say *"start the toolchain"*,
*"hunt this target"*, *"evaluate targets"*, or *"harpe-scout"*. The skill
(`skill/audit-kit/SKILL.md`, symlinked into the OpenCode/Qoder skill dirs) drives
the whole chain.

```bash
make hunt TARGET=/path/to/target     # full OFFSEC_MODE loop (fingerprint→scope→route→select→blindspot→hypotheses→runbook→opplan)
make run  TARGET=/path/to/target     # engine run: target in, report + zip out
make plan TARGET=/path/to/target     # routing only
make benchmark                       # detectors vs 8 known-vuln fixtures: recall/precision scoreboard

# Target selection from harpe-scout (the team's ~1225-program aggregator):
make harpe-refresh                   # login -> scrape -> evaluate -> flag NEW targets
make harpe-evaluate HARPE_TOP=25     # rank the best targets to hunt
```

The methodology itself is hardcoded in **`OFFSEC_MODE.md`** — the five laws, the
fixed hunt loop, the ruthless-reiteration rule, and the PoC gate
(NOTHING IS A FINDING TILL THERE IS A POC). The claim store is `pipeline/bin/ledger.py`
(PoC-gated, non-author review, `file:line` that must resolve).

## Why it exists

A serious audit is not a chat with a scanner. It is a pipeline of claims that
survive adversarial review: a hypothesis is written down, another role attacks
it, the author answers, and only then does a triager confirm it with a rerun.
audit-kit packages that discipline together with the engines that feed it:

- **Streatham** - the claim pipeline: property tree, challenge/rebut, triage,
  executed and static confirmation tracks, budgets, append-only state.
- **zen** - the Solidity audit methodology (fizz, solidity-auditor, x-ray).
- **zed** - the offensive security engine and playbooks (Kali tooling).
- **fv-skills (FVS)** - Lean 4 formal verification: a Rust auto track via
  Aeneas and a crypto/paper track.

## Quick start

```bash
make hunt TARGET=/path/to/target    # full OFFSEC_MODE loop (default intensity: max)
make status                        # engines and sandbox images
make plan TARGET=/path/to/target    # routing only
make formal TARGET=... OUT=...      # formal-verification staging
make differential TARGET=... OUT=... REFERENCE="cmd-a" CANDIDATE="cmd-b"

# The hunt loop stages, individually:
make lead       TARGET=...          # scope assessment + highest-value target selection
make fingerprint TARGET=...         # pre-hunt value-flow map (--selftest checks rule precision)
make blindspot  TARGET=...          # AI & developer blindspot code-shape scan (22 checks)
make reiterate ENGAGEMENT=...       # ruthless-reiteration dispatch runbook
make opplan-status ENGAGEMENT=...   # objective DAG: ready frontier + tested coverage
make harpe-scout-list               # list targets from harpe-scout.pxxl.pro
make knowledge                      # distilled offsec knowledge base

# Claim store (PoC-gated, non-author review):
pipeline/bin/audit.py ledger add    --target x --id ID --state NO_SIGNAL --title "..."
pipeline/bin/audit.py ledger review --target x --id ID --by reviewer --file src/Foo.sol:42
pipeline/bin/audit.py ledger promote --target x --id ID --state REPRODUCIBLE --poc /tmp/opencode/poc.t.sol
pipeline/bin/audit.py triage --engagement engagements/x   # stage the triage skill
```

## MCP servers (registered in OpenCode, listed in `toolchain.json`)

The toolchain also runs as MCP servers, so an agent can call them as tools in any
session (`opencode mcp list` shows them; config lives in
`~/.config/opencode/opencode.jsonc`):

| Server | Type | What it gives the workflow |
|---|---|---|
| `offsec-browser` | local | The web/API PoC runtime: real Chromium - navigate, evaluate JS, capture console/network, **intercept and tamper requests**, replay server-side, cookies/localStorage, XSS reflection+execution proof, CSRF form submit, postMessage, one-shot `auto_recon`, IDOR/BOLA privilege-pair contexts, DOM taint scan. Also attaches to an existing profile without breaking it. |
| `rouge-kali` | local | Offensive-security skills as MCP resources/prompts: web/app analyzer, smart-contract auditor, Kali pentest suite, web3shell, red-team triage. |
| `audit-kit` | local | The audit methodologies themselves (Streatham, zen, zed, web3shell, triage) served as resources. |
| `bountyforge` | local | Bounty-hunt orchestration with attack-vector references for web/API, Solidity, Move and Solana. |
| `deepwiki` | remote | AI documentation over GitHub repositories - ingest and upstream-diff context. |
| `etherscan` | remote | Read-only EVM chain data: verified sources, ABIs, blocks - deployment measurement. |

They extend the workflow; they do not replace the discipline: their output is
NO_SIGNAL until re-checked against the source, exactly like any engine.

## What a hunt does

| Stage | Output |
|---|---|
| fingerprint | `fingerprint.json` — value IN/OUT map, guard+CEI analysis, exploit paths attributed to `file:line` (unguarded-source, cei-violation, share-inflation, oracle-unfreshed, weak-entropy) |
| scope | `scope.json` — the target's own SECURITY/bounty docs + in-scope addresses |
| route | stack + engine plan (`plan.json`) |
| select | `targets.json` — top-12 value targets scored (write paths, boundary math, cross-contract state) |
| blindspot | `blindspots/blindspots.json` — 22 AI/dev blindspot code-shape checks (16 grep + 6 structural, comments stripped) |
| hypotheses | `hypotheses.json` — knowledge classes pre-loaded as falsifiable hypotheses |
| reiterate | `reiterate-runbook.json` — dispatches tagged `origin=surface\|pattern\|valueflow\|differential\|proofread`, each linked to an objective |
| opplan | `opplan.json` — objective DAG: ready-leaf dispatch, typed outcome + evidence, blocked ≠ coverage |
| crossref / proofread / abstraction | `leads.json`, `proofread-hypotheses.json`, `abstraction.json` — differential oracles, self-critique, bug-class co-occurrence |
| ledger | `ledger.jsonl` — append-only claim store (PoC-gated, non-author review) |
| surface | target inventory (`surface.json`) |
| zen | 12 Solidity audit bundles (Solidity only) |
| formal | FVS track plan, scope template, ordered commands |
| differential | native harness plan for the routed stack |
| package | `report.md` + `<name>-result.zip` |

`--intensity standard|intense|max` decides how many stages run. Every stage is
mechanical: it leaves a file behind and never claims a finding by itself.
The PoC gate is enforced by `ledger.py`: `CONFIRMED`/`REPRODUCIBLE` require a
`--poc` path that exists under `/tmp/opencode`.

`make benchmark` is the scoreboard: 8 known-vuln Buggy/Fixed fixture pairs,
per-detector recall/precision, union coverage (currently 8/8). It runs
`fingerprint --selftest` first — 30 precision assertions that lock the
false-positive classes a fixture pair cannot express (deadline checks,
blockhash integrity checks, comments that would otherwise satisfy a guard).

## Incident replay (recall measurement against real exploits)

`make replay` measures the detector against 947 historical exploit PoCs from
DefiHackLabs, instead of the 8 hand-written fixtures:

```bash
make replay-index    # parse README ground truth -> incidents.json (cached)
make replay-fetch    # fetch each incident's verified source (Sourcify, then Etherscan)
make replay          # scan the VULNERABLE source, score against EXPECTED path types
```

Ground truth is two-tier: Tier A = protocols named in `knowledge/defihacklabs.md`,
Tier B = deterministic keyword rules over the README incident description (the
matched keyword is stored as evidence). Only bug classes the fingerprint can
express count toward recall; incidents whose source cannot be verified are
excluded from the denominator. Results land in `benchmark/replay-results.json`
(committed); fetched sources cache under `~/.cache/audit-kit/replay/` (outside
the repo). Re-run `replay index` after any edit to `EXPECTED` in `replay.py` —
the index caches it.

Current: class-level recall 75/77 = 97% (2 misses are source-coverage, not
detector gaps). The gap history is itself a finding-generator: each miss was
either a detector gap fixed with a selftest (interprocedural CEI, spot-price
oracle, two-step entropy grind) or an unverifiable source excluded by rule.

## Integrated tools
104 tools surveyed (2026-12-26); the best 11 integrated into `tools/`, renamed.
Full survey + verdicts + learnings: `knowledge/pashov-hub-survey.md`.

| Tool | Upstream | Role in the loop |
|---|---|---|
| `proofgate` | KhomDev/realism-gate | **PoC realism gate** — finds PoCs that pass because the test cheated. Ledger checks existence; proofgate checks realism. |
| `precedent` | KhomDev/priorart | **Prior-art gate** — "found before / excluded / payable?" before a report leaves. |
| `arbitrate` | heavyw8t/The-Judge | Finding adjudication — external scorer, anti-consensus. |
| `forkproof` | cholakovvv/foundry-poc-mainnet-fork | Mainnet-fork PoC against real deployed contracts. |
| `sentinel` | trailofbits/skills | ToB security testing methodology (875 md). |
| `oraclescan` | GPTScan | GPT + static (ANTLR) logic-bug engine. |
| `lattice` | zksecurity/zk-skills | ZK soundness/completeness review (beyond zen). |
| `bulwark` | OpenZeppelin/openzeppelin-skills | OZ secure-dev patterns. |
| `vyperlens` | rafael-abuawad/skills | Vyper audit + fuzz (fills the Vyper gap). |
| `starkproof` | itsolaph/cairo-pocsmith | Cairo/Starknet PoC (fills the Cairo gap). |
| `nearwatch` | SlotZeroSecurity/yoctoarmor | NEAR audit (fills the NEAR gap). |

`make tools` lists them; `make proofgate` / `make precedent` build the two Rust
engines. The crosscutting `crossref.py` engine harvests NO_SIGNAL sections as
differential oracles and matches their guards against unguarded sections.

## What a finding requires

Nothing counts because an agent said so. A claim starts `unverified`, an
independent role challenges it, the author responds, and a triager confirms it -
on the executed track only after two distinct exploit variants and one clean
negative control were rerun from clean snapshots, or on the static track by
re-reading every cited line and recording a falsification attempt. Two tracks
never merge.

## Layout

```
OFFSEC_MODE.md       the hardcoded ruthless hunt methodology (read this first)
pipeline/
  bin/
    audit.py             the pipeline entry point (all subcommands)
    hunt.py              OFFSEC_MODE loop orchestrator
    lead_agent.py        scope assessment + value-target selection
    fingerprint.py       pre-hunt value-flow map + exploit paths (selftest = precision lock)
    blindspot_detector.py  22 AI/dev blindspot code-shape checks (16 grep + 6 structural)
    reiterate.py         ruthless-reiteration dispatch runbook (origin-tagged, objective-linked)
    opplan.py            objective DAG: ready-leaf dispatch, evidence-gated completion
    crossref.py          NO_SIGNAL harvest -> differential leads
    proofread.py         self-critique pass over prior conclusions
    abstraction.py       leads -> bug classes, co-occurrence = escalation heat
    dashboard.py         live hunt graph (http://127.0.0.1:8777)
    ledger.py            claim store (PoC-gated, non-author review)
    benchmark.py         known-vuln fixture scoreboard (recall/precision/union)
    harpe_scout.py       target selection from harpe-scout.pxxl.pro
    route.py             stack detection + engine routing
    pashov_bundles.py    12 Solidity audit bundles (Solidity only)
    formal_stage.py      FVS formal-verification staging
    differential.py      reference-vs-candidate diff harness
    run_audit.py         one command: target in, report + zip out
    package_engagement.py  zip one engagement
  knowledge/           distilled offsec knowledge base
    defihacklabs.md      955 incidents → 17 root-cause classes
    audit-findings.md    23,625 findings → 12 root-cause classes
    blindspot-patterns.md  14 AI/dev blindspot patterns
  benchmark/fixtures/  8 known-vuln Buggy/Fixed pairs (ground truth for the scoreboard)
engagements/         your engagements (gitignored)
Makefile             hunt / run / fingerprint / benchmark / lead / blindspot / reiterate / opplan / harpe-scout / knowledge / plan / formal / differential / dashboard / package
toolchain.json       engine locations, pipeline commands, knowledge base, PoC dir
```

## Requirements

- Python 3.10+; the pipeline itself is stdlib-only.
- Per engine, optional host tooling: Kali tools (zed scanners), Docker (PoC
  sandboxes), Lean 4 + lake and Rust + Aeneas/Charon (FVS proofs), Foundry,
  Sui/Aptos CLIs. Missing tools are reported and the stage continues.

## Notes

Engagements are never committed. Only test accounts you own; the report gate
keeps impact separate from likelihood, and severity follows the program's
taxonomy when there is one.

Engine licenses: zen MIT, fv-skills MIT, zed Apache-2.0.

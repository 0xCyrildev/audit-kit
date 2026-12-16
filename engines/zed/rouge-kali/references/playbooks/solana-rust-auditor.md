# Track C: Solana Rust Auditor

## Overview

Independent track for Solana program security auditing (Anchor, Native `solana_program`, Pinocchio). Uses `~/.claude/skills/auditor-skill/` (1,346 checks, 131 known attack vectors, 12 protocol methodologies) as the execution engine, fused with the solana-dev skill (LiteSVM/Surfpool/Mollusk harnesses, correct-pattern knowledge, RPC validation) and rouge-kali governance (verbosity engine, PoC gate, persistent state, report policy).

State directory: `~/rouge-kali-state/<target>/solana/`

## Verbosity Quick Reference

| Phase | Standard | Intense | Maximum | Probe |
|-------|----------|---------|---------|-------|
| C1 Structure Probe | Entry points + exact-match invariants | + cross-ref guards, protocol type | + delta-write extraction, hypothetical invariants | Exhaustive: every instruction × account × caller matrix |
| C2 Checklist Engine | Core checklists 01-07 | + protocol methodology + framework idioms | + ALL 131 vectors + full tree | + every call site, dev/CI/off-chain Rust (20) |
| C3 Adversarial Audit | Independent agents | Cross-agent compound chains | "Prove UNSAFE" + real-time inter-agent | — (agents consume C1 map) |
| C4 Dynamic Proof | cargo-audit + 300s fuzz | + clippy -D warnings + 600s trident | + LiteSVM PoC every finding + 24h fuzz | PoC on every accessible path |
| C5 Economic & Ops | Surface checks | + sim scenarios | + manipulation cost-vs-profit + upgrade authority | + full bypass matrix on authorities |
| C6 Triage & Report | Direct findings | Compounds + chains | Full graph + guardrail deconstruction | + bypass matrix + structure map appendix |

## Phase C1 — Structure Probe (read-only, passive)

Build the ground-truth map of the program. **Nothing else reads raw source — every later phase queries this map.**

```bash
mkdir -p ~/rouge-kali-state/<target>/solana/

# Enumerate programs, instructions, accounts
find <target> -name "*.rs" -type f | grep -E "programs/|src/"
grep -rn "pub fn " --include="*.rs" <target>/programs/ | sort > structure/instructions.txt
grep -rn "derive(Accounts)" --include="*.rs" <target>/programs/ | sort > structure/account_structs.txt
grep -rn "pub \w+: Account<'info\|UncheckedAccount\|AccountInfo" --include="*.rs" <target>/programs/ | sort > structure/accounts.txt

# PDA seeds + constraints (Anchor has_one, seeds, signer, owner)
grep -rn "seeds = \|bump\|has_one\|#[account(.*)]" --include="*.rs" <target>/programs/ | sort > structure/pdas.txt
grep -rn "signer\|mut \|init\b" --include="*.rs" <target>/programs/ | sort > structure/constraints.txt

# CPI graph + authority flows
grep -rn "invoke\|invoke_signed\|cpi::" --include="*.rs" <target>/programs/ | sort > structure/cpis.txt
grep -rn "transfer_authority\|authority\|owner" --include="*.rs" <target>/programs/ | sort > structure/authorities.txt

# State machines + economic flows
grep -rn "enum.*State\|enum.*Status\|u8" --include="*.rs" <target>/programs/ | sort > structure/state_machines.txt
grep -rn "amount\|fee\|rate\|price\|oracle\|swap\|lend\|borrow" --include="*.rs" <target>/programs/ | sort > structure/economic.txt
```

### Structure Map Output (mandatory)

Write `~/rouge-kali-state/<target>/solana/structure_map.json`:

```json
{
  "programs": [],
  "instructions": {"name": {"signers": [], "accounts": [], "writes": [], "cpis": []}},
  "accounts": {"name": {"fields": [], "written_by": [], "seeds": [], "owner": ""}},
  "pda_seeds": {},
  "cpi_graph": {"to": [], "authority": ""},
  "state_machines": [],
  "economic_flows": [],
  "guardrails": [],
  "upgrade_authority": null,
  "deploy_info": {}
}
```

### Probe Verbosity — Exhaustive Matrix

At Probe verbosity, C1 produces the full matrix: **every instruction × every account × every caller state** (authority / non-authority / PDA / token-2022 holder), every possible state transition, and the complete guardrail inventory (owner checks, signer checks, constraint checks, close-account patterns, reinitialization guards, upgrade authority). Every node is cataloged — nothing is assumed safe because it "looks internal."

## Phase C2 — Checklist Engine (auditor-skill)

Follow `~/.claude/skills/auditor-skill/SKILL.md` scope-gated loading: discover → declare scope → load on demand.

### Standard

- Load checklists 01-07 (Rust on-chain: Account Validation, Access Control, Arithmetic Safety, CPI & PDA Safety, State Machine & Lifecycle, Economic & Logic Attacks, OpSec & Governance — 517 items)
- Item-by-item verdicts against the C1 map

### Intense (add)

- Protocol methodology file from `references/methodologies/` (lending, AMM/CLMM, perps, oracles, stablecoins, liquid staking, governance, bridges, multisig/custody, Token-2022, NFT marketplaces, launchpads)
- Framework idiom files: `references/framework-idioms/{anchor,native,pinocchio}.md`
- Cross-checklist compound detection

### Maximum (add)

- ALL 131 known attack vectors (phase + language + feature gated via `known-vectors/INDEX.md`)
- Vuln-class deep dives: `references/vuln-classes/` (reentrancy-CPI, flash-loan price manipulation, oracle manipulation, missing access control, private key leaks)
- Invariant catalog + economic hypothesis generation

### Probe (add)

- Checklist 20 (Rust off-chain services — geysers, indexers, backend signers) + every dev/CI-touched `.rs`
- Every call site in the structure map gets a verdict — no function is skipped
- Lockfile/dependency drift, build tooling review

## Phase C3 — Adversarial 12-Agent Audit

12 Solana-native agents, each consuming the C1 map (not raw source). Agent instruction scales with verbosity:

| Verbosity | Instruction | Cross-Agent |
|---|---|---|
| Standard | "Find vulnerabilities in your specialty" | Independent |
| Intense | "Find AND hypothesize compound chains across ALL agents" | Post-hoc orchestration |
| Maximum | "Assume EVERY instruction is vulnerable. Prove it is NOT." | Real-time inter-agent |

### The 12 Agents (Solana specialization)

| # | Agent | Focus |
|---|---|---|
| 1 | **Signer & Authority** | Missing signer checks, authority confusion, `signer` vs `mut` misuse, PDA-signer misuse |
| 2 | **Account Validation** | Missing owner checks, type cosplay, account confusion, duplicated accounts, close-account reuse |
| 3 | **PDA & Seeds** | Non-canonical bumps, seed collisions, PDA sharing, unconstrained seed derivation |
| 4 | **CPI & Reentrancy** | Unchecked CPI, authority passed into CPI, reentrancy via CPI (incl. cross-program), `invoke_signed` misuse |
| 5 | **Arithmetic & Math** | Overflow/underflow, rounding, fee math, decimal scaling, precision loss |
| 6 | **Economic Security** | Oracle manipulation, flash loans, MEV, fee extraction, price impact, liquidation logic |
| 7 | **State Machine** | Missing state transitions, reinitialization, uninitialized account abuse, lifecycle bypass |
| 8 | **Token Integration** | SPL Token / Token-2022 assumptions, transfer hooks, mint authority, freeze authority, delegation |
| 9 | **Boundary & Edge** | Array bounds, iterator exhaustion, rent-exemption, compute unit exhaustion, zero-copy safety |
| 10 | **Numerical Gap** | Spec vs code mismatch, IDL drift, discriminator issues |
| 11 | **Trust Gap** | Undocumented trust, upgrade authority risk, admin backdoors, multisig weakness |
| 12 | **Flow Gap** | Cross-instruction sequencing, transaction-order assumptions, missing checks between instructions |

### Per-Agent Output

```
Agent <N> — <Name>
Target: <program>.<instruction>()
---
Finding Type: [Vulnerability | Lead | Informational]
Severity: [Critical | High | Medium | Low | Info]
Location: <file>:<line>
Description: <what and why>
Exploitation Path: <step-by-step, referencing structure_map facts>
PoC Blueprint: <litesvm test sketch or Trident fuzz target>
Conditions Required: <prerequisites>
Compound Potential: <which other agent findings to chain with>
```

### Maximum Agent Bundle

```
You are Agent <N> — <Name>.
YOU MUST ASSUME THE CODE IS VULNERABLE. Your job is to find ALL possible
exploitation paths, including those requiring 4+ independent conditions.
Every require!() is a challenge. Every account is a target. Every CPI is
an entry point. Prove the code is UNSAFE.
Structure map facts: <structure_map.json for this agent's domain>
Other agents' findings: <all_other_agent_outputs>
```

## Phase C4 — Dynamic Proof (solana-dev harness layer)

Every finding from C2/C3 MUST pass PoC verification before severity (rouge-kali PoC gate). The solana-dev skill provides the harness knowledge (LiteSVM, Surfpool, Mollusk, Kit clients).

### Static Sweep

```bash
cargo-audit audit 2>&1 | tee sweep/cargo_audit.txt
cargo clippy -- -D warnings 2>&1 | tee sweep/clippy.txt
cargo deny check 2>&1 | tee sweep/deny.txt
cargo geiger --all-features 2>&1 | tee sweep/geiger.txt
# Soteria (Anchor static analysis) if available
soteria -analyzeAll 2>&1 | tee sweep/soteria.txt
```

### PoC Verification (per finding, ≥3 variants)

| Verbosity | PoC depth |
|---|---|
| Standard | Direct-match findings only, single variant |
| Intense | All findings, ≥2 variants |
| Maximum | All findings, ≥3 variants + full chain execution |
| Probe | ≥3 variants on EVERY accessible path |

```
For each finding/chain:
  1. Write LiteSVM PoC (litesvm crate, solana 3.x line — see
     solana-dev references for version-pinned harness patterns)
  2. Variant A: direct trigger        Variant B: alternative caller/account
     Variant C: chained precondition  (+ more for chains)
  3. Any variant succeeds → CONFIRMED, assign severity
  4. All fail consistently → REJECTED, document why
  5. Inconsistent → UNCLEAR, flag for manual review
```

### Fuzzing

```bash
# Trident (Anchor fuzzing)
trident fuzz run-hfuzz 2>&1 | tee fuzz/trident.txt
# Foundry-style invariant fuzzing via solana-dev Surfpool/LiteSVM
FOUNDRY_FUZZ_RUNS=1000000 forge test --match-contract <Target>Fuzz -vv 2>&1 | tee fuzz/invariants.txt
```

| Verbosity | Coverage | Timeout | Properties |
|---|---|---|---|
| Standard | Core instructions | 300s | 10-15 per contract |
| Intense | All instructions | 600s | 25-50 per contract |
| Maximum | 100% paths | 3600s+ | All + hypothetical/contradictory |
| Probe | Every path in structure map | Unlimited | All + negative + compositional |

### On-Chain Validation (solana-dev RPC lookups)

For findings that depend on live state: verify assumptions via public RPC — account existence, owner, upgrade authority, deployed program version. THEORETICAL → CONFIRMED or REJECTED based on reality.

## Phase C5 — Economic Simulation & Operational Security

### Economic Sim (DeFi programs only)

For every economic finding, simulate exploitation profitability:

```
Scenario: flash loan → manipulate oracle → drain position
  Cost: flash-loan fee + manipulation cost
  Profit: drained value
  Verdict: profitable? → CONFIRMED HIGH/CRITICAL
          not profitable? → THEORETICAL, document threshold
```

### Operational Security

- Upgrade authority: who holds it, single-key risk, proxy/CPI upgrade patterns
- Multisig / custody structure
- Deploy process: `solana deploy` runbook vs release gates
- Emergency pause / circuit breaker existence
- Checklist 07 (OpSec & Governance) verdicts at Intense+

### Probe — Authority Bypass Matrix

At Probe: EVERY authority in the structure map × EVERY bypass technique (upgrade-authority hijack, PDA-signer tricks, cross-program authority reuse, token-2022 hook bypass) — tested, results recorded in `bypass_matrix.json`.

## Phase C6 — Triage & Report

### Triage Gate (MANDATORY)

```
CONFIRMED:  ≥1 PoC variant succeeded → severity assigned
UNCONFIRMED: PoC not attempted or failed → THEORETICAL, NO severity
REJECTED:   consistently unexploitable → internal state only
```

### Report

Verbosity-appropriate depth (see SKILL.md Step 5). Probe adds: structure map appendix, accessibility matrix (instruction × caller × result), bypass matrix (authority/guardrail × technique × result).

Professional report policy applies: neutral methodology, no skill/tooling names, severity language only.

### Stop When Conditions

- [ ] Structure map complete — every instruction, account, PDA, CPI, guardrail cataloged (C1)
- [ ] Checklist verdicts recorded for every in-scope item (C2)
- [ ] All 12 agents completed, compound chains extracted (Intense+)
- [ ] Static sweep executed and triaged (C4)
- [ ] Every finding PoC-verified ≥3 variants, CONFIRMED/THEORETICAL/REJECTED assigned (C4)
- [ ] Economic sim completed for DeFi findings (Intense+)
- [ ] Upgrade authority + operational security reviewed (C5)
- [ ] Report generated with verbosity-appropriate depth (C6)

## Integration Notes

- **Execution engine**: `~/.claude/skills/auditor-skill/SKILL.md` (scope-gated loading, OUTPUT-RULES.md, FULL-AUDIT.md)
- **Harness layer**: `~/.agents/skills/solana-dev/SKILL.md` (LiteSVM/Surfpool/Mollusk, Kit clients, RPC quick lookups, security.md cross-check)
- **State**: `~/rouge-kali-state/<target>/solana/` — persistent, never `/tmp`
- **PoC gate**: rouge-kali rules — ≥3 variants, no severity without proof

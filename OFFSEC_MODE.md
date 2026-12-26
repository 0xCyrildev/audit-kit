# OFFSEC MODE — the ruthless hunt methodology (hardcoded)

This is the consolidated offsec mode for every authorized hunt. It replaces ad-hoc
judgment with a fixed, unforgiving procedure. Nothing here is optional guidance;
each rule is enforced by a pipeline component or the ledger.

Read together with `~/PREDATOR.md` (§1–§33, selection & judgment) and
`~/WEB3SHELL.md` (Web3 execution methodology: invariants, positive controls,
differential oracles, four harness archetypes, coverage ledger).

---

## The five laws (no exceptions)

1. **NOTHING IS A FINDING TILL THERE IS A POC.**
   A hypothesis without a reproducible PoC under `/tmp/opencode` is not a finding,
   not a candidate, not "notable". It stays at its evidence-ladder state and the
   hunt moves on. No exceptions, no "strong lead" language, no promotion on
   plausibility.

2. **The evidence ladder is a one-way ratchet you must climb.**
   `NO_SIGNAL → WEAK_SIGNAL → INTERESTING → LIKELY → CONFIRMED → REPRODUCIBLE`.
   You may not report `LIKELY` as `CONFIRMED`. Every promotion needs a named
   boundary violation and reproducible behaviour.

3. **Run a control first.**
   Before any hypothesis: repeat it, verify identity and ownership, confirm the
   response is not cached or public, and ask whether the behaviour is intentional.
   If evidence contradicts the hypothesis, record `NO_SIGNAL` and move on — do
   not nurse a dead claim.

4. **Scope is the brake.**
   The program's own docs (SECURITY.md / bug-bounty terms) are authoritative.
   A hostname is not scope. Out of scope means stop and say so, in writing.

5. **Nobody signs their own work.**
   Every claim needs a non-author review naming a `file:line` that resolves.
   A tool that ran and failed may be failing on the harness, not the target.

---

## The hunt loop (fixed cycle — run it, do not improvise it)

```
SCOPE → ROUTE → SELECT → SURFACE → BLINDSPOT SCAN → HYPOTHESES
   ↑                                                        |
   |         [repeat until falsified or REPRODUCIBLE]        |
   |                                                        v
REPORT ← ESCALATE ← REVIEW ← CONFIRM ← PoC ← REFUTE ← TRIAGE
```

### Stage 1 — SCOPE (lead agent, `audit.py lead`)
- Read the target's own SECURITY.md / bug-bounty docs (root AND `docs/`).
- Extract in-scope addresses/contracts; the program's taxonomy and impact
  definitions win over any severity instinct.
- Record exclusions (known-issues, audits dirs, whitepaper design, docs-vs-code
  diffs, read-only results, events) — but treat each exclusion as a roadmap
  (blindspot BS-13), not as an excuse.
- Write `engagements/<name>/scope.json`.

### Stage 2 — ROUTE (`audit.py plan`)
- Stack detection (EVM/Solidity, Solana/Anchor, Sui Move, web2). Wrong engine =
  wrong failure model. `route.py`'s `LANGUAGE_OVERLAYS` decides; never apply
  `forge`/`medusa`/`cast` to Anchor or a Move package.

### Stage 3 — SELECT (lead agent)
- Score every contract/file for value: write paths, boundary math (CAP, width
  casts, saturating adds), cross-contract state ordering, oracle-dependent
  pricing, permissionless entry points, WP-vs-code formula differences.
- Top 12 files go to `engagements/<name>/targets.json`. Selection is a
  hypothesis list, not a coverage claim — full surface map still comes from
  recon.

### Stage 4 — SURFACE (offsec-recon subagent, per target)
- Map the exact surface: functions, callers, storage slots touched,
  cross-contract calls, test coverage count. `file:line` for every claim.
- Machine facts only. No severity. No conclusions.

### Stage 5 — BLINDSPOT SCAN (`audit.py blindspot`)
- 14 blindspot patterns (saturation, cross-contract ordering, lazy cursors,
  one-shot gates, permissionless budgets, bitmap collisions, width casts,
  div-by-zero, oracle-down settlement, unreachable windows, fuzz budget,
  view-vs-write disagreement, known-issues interactions, unproven
  unreachable claims). Each is a falsifiable hypothesis, not a finding.
- `INTERESTING` (code shape present) → must be refuted or PoC'd. `NO_SIGNAL`
  stays recorded so it is never re-hunted blindly.

### Stage 6 — HYPOTHESES (knowledge pre-load)
- Pre-load from `knowledge/defihacklabs.md` (955 incidents → 17 root-cause
  classes), `knowledge/audit-findings.md` (23,625 findings → 12 classes), and
  `knowledge/blindspot-patterns.md`. Every knowledge entry is a hypothesis to
  FALSIFY, never a claim.
- Plus two non-checklist sources: divergent self-consistency oracles and
  construct-backward attack trees (from C1–C7 terminals to a `file:line`).
- **Deep-research corpus** (`knowledge/research/`, start with
  `SYNTHESIS-offsec-blindspots.md`): Lean 4 formal verification, post-quantum
  cryptography, quantum threats to blockchains, and ZK/PQC intersection. These
  yield 12 offsec-actionable blindspot classes (migration-implementation bugs,
  the `ecrecover` assumption, stateful-scheme misuse, translators-as-TCB, the
  spec-is-the-vulnerability rule, "formally verified" as a coverage table,
  constant-time regressions, the authentication frontier, BN254/classical curve
  breaks, MPC/FHE exploitability, AI-assisted cryptanalysis, crypto-agility).
  The meta-pattern: **trust boundaries are the attack surface** — hunt the deltas
  between "what is promised" and "what is deployed."

### Stage 7 — TRIAGE & REFUTE (offsec-refuter subagent, per hypothesis)
- ONE genuine attempt per hypothesis: boundary value, empty collection,
  cross-contract ordering, oracle-down. Read `file:line` before claiming
  anything.
- Verdicts: `REFUTED` (file:line why it cannot hold), `NO_SIGNAL`, or
  `INTERESTING` (exact boundary-violating input + `file:line`).
- **Refutation is success, not failure.** A falsified hypothesis closes a
  branch permanently; it never comes back as "promising".

### Stage 8 — PoC (offsec-poc subagent, ONLY for INTERESTING)
- Forge/Foundry PoC under `/tmp/opencode` ONLY. Never inside the target tree.
- Run it. Capture the revert/trace. The exact boundary violation must be
  observable in the output.
- **Realism gate (`proofgate`):** a PoC that passes because the test *cheated*
  (owner-storage write, admin prank, invented victim balance, empty assert) is
  not a proof. Run `proofgate` on every PoC; a PoC that fails realism stays at
  `INTERESTING`, never `REPRODUCIBLE`.
- PoC fails to reproduce → `NO_SIGNAL`. PoC reproduces AND passes realism →
  ledger grant `CONFIRMED`, then `REPRODUCIBLE` after independent rerun.

### Stage 9 — CONFIRM & REVIEW (non-author, `file:line`)
- Reviewer names the `file:line` of the boundary violation; it must resolve.
- Reviewer reruns the PoC themselves. Author never signs their own work.
- **Adjudication (`arbitrate`):** an external adjudicator (distinct model/agent)
  scores the finding — this is the anti-consensus check. Distinct models on
  distinct artifacts, never ten agents nodding at one summary.

### Stage 10 — ESCALATE (chain to maximum severity)
- Chain demonstrated primitives: reentrancy + access control = theft; oracle
  manipulation + no slippage = insolvency; width truncation + one-shot gate =
  freezing; unauth mint + cap bypass = unauthorized mint.
- Impact, likelihood, exploitability and blast radius stay SEPARATE. Severity
  follows the program's documented taxonomy. A Critical nobody could afford is
  refused by the gate.

### Stage 11 — REPORT & PACKAGE
- **Prior-art gate (`precedent`):** before a report leaves, run precedent —
  "has this been found before, is it excluded, can it be paid?" A novel finding
  that is actually known/excluded is worth nothing. Answers with quoted lines +
  page numbers, never a verdict.
- Findings: title, classification, `file:line` or request/response, impact,
  reproduction, fix. Short and coherent; long-form belongs in `docs/`.
- Redact secrets; keep the evidence. Package with `audit.py package`.

### Cross-cutting — NO_SIGNAL harvest & cross-match (`crossref.py`)
A NO_SIGNAL section is not a dead end — it is a **differential oracle**.
Everything learned from it (pattern, guard, invariant, boundary) is harvested
and matched against every OTHER section. The rule:

    pattern present in A (guarded, safe) + pattern present in B (unguarded)
    => B is a lead; the delta is the hypothesis.

`crossref harvest` extracts guarded shapes + NO_SIGNAL learnings;
`crossref match` ranks leads by how surgical the delta is (guard in same-dir
file, external/public write fn, mixed guards); `crossref chain` feeds the top
leads into the reiteration runbook as first-class differential hypotheses. This
is how high-value vulns are found by reference, not luck: the safe section
proves the developer KNEW the pattern needed a guard, the unsafe section proves
they forgot it there.

---

## Ruthless reiteration (the anti-give-up rule)

A hypothesis is not dropped because it is uncomfortable. It is dropped only when
a refutation names `file:line` why it cannot hold, or a PoC fails to reproduce.
The iteration loop per hypothesis:

1. Formulate from a blindspot pattern, knowledge class, or surface finding.
2. Recon gathers the artifact (surface map, code shape, state).
3. Refuter makes ONE genuine break attempt (boundary / empty / ordering /
   oracle-down — try all four before concluding).
4. Refuted → `NO_SIGNAL`, move on. (No giving up — just next.)
5. INTERESTING → PoC under `/tmp/opencode`.
6. PoC passes → `CONFIRMED` → non-author review (`file:line`) → `REPRODUCIBLE`.
7. Escalate by chaining with other demonstrated findings.

`audit.py reiterate <engagement>` generates the dispatch runbook (one prompt per
sub-agent, different artifact per agent — never the same summary). Execute each
dispatch via the `subagent` tool and record results.

---

## Sub-agent discipline

- Three roles, each a DIFFERENT artifact or falsifier: `offsec-recon` (surface),
  `offsec-refuter` (one genuine break attempt), `offsec-poc` (reproducible
  proof). Never two agents on the same summary — that produces consensus, not
  corroboration.
- Subagent output is `NO_SIGNAL` input until the primary re-checks it and the
  ledger grants a state. Nothing a subagent says is a finding, evidence, or a
  quote until then.
- New child sessions start with fresh context: include all relevant scope, the
  `file:line` under test, and the falsifier.

## MCP tool integration

- `rouge-kali` / `audit-kit` / `bountyforge` skill servers, `offsec-browser`,
  `deepwiki`, `etherscan` are registered in `toolchain.json`. Use them as tools;
  their output is `NO_SIGNAL` until re-checked against source.
- Web/API runtime PoCs (intercept, replay, cookies, XSS proof, IDOR harnesses)
  go through `offsec-browser` (needs Chromium). Etherscan tools are read-only
  public explorer data.

## Traps (each produced a false result once)

- A pipe reports the pipe's exit code. Capture rc to a file.
- `grep` on a binary finds the match and prints nothing. Use `grep -a`.
- A `while read` loop fed by a pipe runs in a subshell — counters die with it.
- The `Read` tool can render a line with characters missing. `grep -n` the bytes.
- An Edit whose oldString covers more than newString deletes the difference and
  reports success. `git diff --stat` after any no-op edit.
- Re-read a quoted line; never recall it. On 2026-10-03 three contract candidates
  were each refuted by opening the file — the code said the opposite of what the
  reasoning assumed.

## Evidence discipline per engagement

- Every claim goes in `engagements/<name>/ledger.jsonl`. No engine output
  outside the ledger.
- State changes are recorded with `log` entries; `file:line` refs resolve.
- Blindspot scan results persist to `engagements/<name>/blindspots/`.
- Findings + escalation persist to `engagements/<name>/findings.json`.
- PoCs live under `/tmp/opencode` only; engagement copies are packaged, not
  left in target trees.
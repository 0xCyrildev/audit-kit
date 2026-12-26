# Engagement playbook - how I run an audit

Generalized from the Derive v3 engagement. Applies to any target: EVM, Solana, Move, Rust,
web/API, infra. The stack changes the tools; the discipline does not.

## Phase 0 - Authorize before anything

- Get the signed scope: asset list, exclusions, PoC requirements, payout terms, KYC.
- Write down the mutation rule explicitly (e.g. "testnet mutations only, no mainnet, no DoS").
- Hard rule: a hostname is not scope. Never expand from DNS, certificates, code or links.
- If scope is unknown, state what is needed in text and stand by - do not guess.

## Phase 1 - Ingest the target as evidence, not text

- Pull verified sources for every in-scope deployment, plus dependency context.
- Hash-compare duplicate copies; diff vendored code against upstream.
- Record provenance: commit, compiler, explorer link, proxy/implementation pairs.
- Build a target map: chains, proxies, admins, owners, tokens, bridges, keepers.
- MCP in this phase: `etherscan` for verified sources, ABIs and blocks of in-scope deployments; `deepwiki` for the repository's own documentation.

## Phase 2 - Route by stack

- Classify the target (EVM/Solana/Move/Rust/web/infra) per artifact.
- Never trust a single-stack plan for a mixed target (a dApp workspace is several targets).
- Pick engines per stack; all of them report into ONE ledger.

## Phase 3 - Breadth: many engines, one ledger

- Dispatch specialist agents, each on a different artifact or falsifier - never the same summary.
- Treat every agent output as NO_SIGNAL input until re-checked against source.
- MCP: the skill servers (`rouge-kali`, `audit-kit`, `bountyforge`) serve these methodologies as resources - load the matching skill instead of re-deriving it.
- Ledger discipline, evidence ladder:
  `NO_SIGNAL -> WEAK_SIGNAL -> INTERESTING -> LIKELY -> CONFIRMED -> REPRODUCIBLE`
- Gates refuse words: an observation, resolvable file:line refs, a quote that exists in the file,
  a mechanism, and independent review for the top rungs.
- One record per root cause; fold restatements into the canonical row with a note.

## Phase 4 - Depth: read with adversarial intent

- Read every in-scope file yourself at some point.
- Hunt classes, not vibes: accounting, access control, replay, sentinel aliasing, rounding
  direction, unchecked calls, initializers, upgrade safety, cross-chain conservation, decimals,
  signature/digest binding, reentrancy, force-feeding, storage collisions.
- Methods that have paid: cross-bundle diffing, first-party copy hashing, upstream comparison,
  raw-call/cast/assembly pattern sweeps, comment-marker sweeps ("trust", "assume", "never").

## Phase 5 - Measure the deployment

- Read-only sweeps: owners and thresholds, proxy admins, peers, decimals/rates, supplies vs
  backing, escrow vs liabilities, paused flags, role holders.
- Compare measured vs expected (verified impls, multisig policy).
- A flag is a lead, not a finding (1-of-2 Safe, ownerless ProxyAdmins, single-key Solana admin).

## Phase 6 - Prove each candidate

- Foundry (or equivalent) harness compiling BYTE-IDENTICAL deployed sources.
- Discipline per PoC: main case, control (same run without the trigger), reverse case, variant.
- Attested capture logs. No PoC, no claim above WEAK_SIGNAL.

## Phase 7 - Differential and formal methods

- Differential oracles: view vs state-changing path, assembly vs reference encoder, real
  contract vs a naive model. Divergence is a lead; triage harness bug vs target bug first.
- Property fuzzing / invariants (forge invariant, medusa) with conservation and monotonicity
  properties.
- Symbolic verification (halmos/kontrol) where tractable; document every blocked property and why.

## Phase 8 - Black-box, only under authorization

- Authorized testnets only; outsider key; compare outsider behavior against admin behavior.
- Observe APIs and state; record every tx hash. Never mutate mainnet; never DoS.
- MCP: `offsec-browser` is the runtime - intercept/tamper/replay in a real browser, prove XSS execution, drive the IDOR privilege-pair contexts; keep every capture as evidence with its hash.

## Phase 9 - Refute before reporting

- For every claim: best argument against, why it failed, the guard read, a reopen trigger.
- Independent reviewer who did not author it. Nobody signs their own work.

## Phase 10 - Chain and prioritize

- Chain composer: a chain exists only if each step is causal. "A then B" is not a chain.
- Severity follows the program's taxonomy; reach class stays separate from impact.

## Phase 11 - Report and package

- Findings table with severity and PoC status; per-finding write-ups (title, severity, file:line,
  mechanism, impact, reproduction, fix); refuted list with reopen triggers; limitations.
- Package layout: `report.md`, `submission/`, `pocs/`, `manifests/`, `triage_specs/`, `repro/`.
- Mark dupes and known issues explicitly; never inflate.

## Anti-patterns (each cost something on Derive)

- Quoting from memory - the gate refused a ref that did not resolve. Re-read the file.
- Reading a harness bug as a target bug - wrong msg.sender, wrong struct index. Fix the harness first.
- Defending a Medium whose trigger is self-inflicted. Downgrade or drop it.
- Calling a display-only view divergence a fund bug.
- Routing a mixed EVM+Solana target as a single stack.
- Mistaking ten agreeing agents for corroboration - they need different artifacts.

## Definition of done

Every in-scope file read; every lead in a terminal state with a reason and a reopen trigger;
every claim at its evidenced rung; the package reproduces from a clean directory.

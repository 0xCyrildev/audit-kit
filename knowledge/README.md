# Offsec Knowledge Base

This directory holds distilled, machine-fact patterns so the hunt agent can
pre-load hypotheses before touching a target.

## Root-cause pattern libraries (pre-hunt hypothesis sources)

- `defihacklabs.md` — SunWeb3Sec/DeFiHackLabs (955 incidents, Foundry PoCs,
  README format `[YYYYMMDD Name - details]`, src/test/YYYY-MM/POC_exp.sol).
- `audit-findings.md` — Zaevlad/audit-findings-dataset (23,625 findings,
  id/file_name/bug_title/bug_desc/bug_poc/bug_rec/bug_sev/bug_sev_raw/bug_weight/bug_full).
- `blindspot-patterns.md` — 14 AI & developer blindspot patterns (saturation,
  cross-contract ordering, lazy cursors, one-shot gates, permissionless budgets,
  bitmap collisions, width casts, div-by-zero, oracle-down, unreachable windows,
  fuzz budget, view-vs-write, known-issues interactions, cross-contract keys).
- `pashov-hub-survey.md` — 104-tool survey of pashov/ai-web3-security with
  integration verdicts + learnings (11 tools integrated into `../tools/`).

## Deep-research corpus (`research/`)

Four in-depth reports (26 Dec 2026) + one synthesis, on Lean / PQC / quantum / ZK:

- `research/lean4-formal-verification.md` — Lean 4 + formal verification for
  security (Charon/Aeneas/hax, EquiVM/Blanc/Verity, Percolator-Lean, Lusterna,
  SymCrypt, Signal Shot, the kernel-bug/trust-boundary attack surface).
- `research/post-quantum-cryptography.md` — PQC standards (FIPS 203/204/205,
  FIPS 206/207 status), the AI-cryptography shock of 2026 (HAWK, Anthropic
  lattice papers, NSA directive), implementation security (side-channel, fault
  injection VU#234332), migration (TLS/SSH/certificates), regulatory deadlines.
- `research/quantum-threats-to-blockchains.md` — quantum threat to ECDSA/secp256k1
  + Ed25519, address-reuse exposure, chain-by-chain PQC migration (Bitcoin
  BIP-360/361/SHRINCS, Ethereum PQAI/Hegotá, Solana, etc.), Q-day estimates.
- `research/zk-pqc-formal-security.md` — post-quantum ZK (BN254 warning, wrapper
  problem, lattice SNARKs), ZK circuit formal verification, verified PQC,
  MPC/FHE attacks, the "everything in between" synthesis.
- `research/SYNTHESIS-offsec-blindspots.md` — **start here.** Extracts 12
  offsec-actionable blindspot classes from the four reports and maps them to the
  hunt toolchain. The meta-pattern: trust boundaries are the attack surface.

Every entry is a **repeatable root-cause pattern** with:
  1. the invariant that breaks,
  2. the detection signal in code,
  3. what a hunter checks first.

These are hypotheses to FALSIFY, not findings. Nothing is a finding until there
is a PoC (per the engagement doctrine).

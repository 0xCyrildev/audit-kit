# Offsec Knowledge Base — distilled from DeFiHackLabs + Zaevlad/audit-findings-dataset

This directory holds distilled, machine-fact patterns extracted from two public
datasets so the hunt agent can pre-load hypotheses before touching a target:

- `defihacklabs.md` — SunWeb3Sec/DeFiHackLabs (955 incidents, Foundry PoCs,
  README format `[YYYYMMDD Name - details]`, src/test/YYYY-MM/POC_exp.sol).
- `audit-findings.md` — Zaevlad/audit-findings-dataset (23,625 findings,
  id/file_name/bug_title/bug_desc/bug_poc/bug_rec/bug_sev/bug_sev_raw/bug_weight/bug_full).

Every entry below is a **repeatable root-cause pattern** with:
  1. the invariant that breaks,
  2. the detection signal in code,
  3. what a hunter checks first.

These are hypotheses to FALSIFY, not findings. Nothing is a finding until there
is a PoC (per the engagement doctrine).

# solana-poc-v6

A read-only census of public Solana PoCs: how many units this static checker
can read, and how many flags it raises. It is **counts only** — there are no
labels, no `measure.py`, no scorer, and no precision number. Nothing here was
downloaded into the repo and nothing is executed.

The scripts are copied from `eval/solana-poc/` (branch
`p1/poc-corpus-2026-11-25`) and repointed at this directory and the v6 cache.
The corpus is the same 40 sources, pinned by commit, as P1.

## Files

| File | What it is |
|---|---|
| `corpus.json` | The 40 source pins, the v6 seed, and the census binary's commit (`frozen_rule_commit`) and version (`frozen_rule_version`). |
| `fetch.sh` | Fetches and verifies every source into `.corpus/solana-poc-v6/` (gitignored). Pointers only. |
| `extract.py` | Writes the PoC blocks that live inside markdown issues and report pages into `.corpus/solana-poc-v6-work/extract/`. |
| `inventory.py` | Builds `inventory.json`: every candidate with tier/kind/include/reason, the dedupe key, the **source-level split**, and `--check` / `--no-overlap`. |
| `inventory.json` | The census inventory: 103 units, 4 duplicates, 99 counted (J 12, X 82, NC 5). |
| `run.py` | Runs a binary over every counted unit; writes `runs/`, `flags/`, `sample.jsonl` under this directory. |

## Commands

From the repo root (the directory that contains `eval/`):

```
python -I eval/solana-poc-v6/fetch.sh          # or: bash eval/solana-poc-v6/fetch.sh
python -I eval/solana-poc-v6/inventory.py --no-overlap
python -I eval/solana-poc-v6/run.py <ABS PATH>/realism-gate.exe
```

## The split

Splits are assigned by **source**, not by flag:

```
int(sha256(seed + "|" + source_id)[:8], 16) % 100:
  0-39 DEV, 40-59 V1, 60-74 V2, 75-99 FINAL
```

No source can appear in two splits. `inventory.py` writes `split_of_source`
and per-unit `split`; the overlap check asserts no counted `dedupe_key` is in
`eval/solana-poc-v3/v4/v5`. Seed: `rg-solana-poc-v6-2026-12-01`.

## Freshness caveat — read before treating any cell as held-out

The P1 pool was **built and labelled by the project author**, and its 197
labels drove the rule changes between 1.0.4 and this census binary. The pool is
therefore **in-sample** for those rules, not held-out, however new it is to
v3/v4/v5. See `reports/SOLANA_V6_CENSUS_2026-12-01.md` §2 for the audit. Do not
quote a precision number from this corpus.

## What is not here

No labels, no `measure.py`, no scorer, no third-party text. The cache is
gitignored. Nothing is committed except the scripts, the corpus pins, the
inventory (counts and hashes) and this README.

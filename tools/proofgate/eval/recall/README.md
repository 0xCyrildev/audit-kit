# Recall from structural mutants

This directory measures whether realism-gate catches a defect it is meant to
catch, using mutants of real PoCs rather than a regex over their text. It
replaces the v2 harness (`eval/v2/recall.py`), whose mutants were often
invalid and whose numbers therefore measured the generator.

> **Superseded (R4, 2026-12-02).** The numbers below were produced by a
> harness with ten defects, listed in `AMENDMENT-R4-2026-12-02.md`. Do not
> cite them, in particular "RG09/TypeScript fails the pre-registration (FN
> lead)": most of those misses were invalid or negated mutants, and the rest
> were tests the rules do not read. The corrected run is `results-r4*.{json,md}`
> and the ungated disclosure run is `results-r4-ungated.*`.

## What is here

- `PREREGISTRATION.md` — the method, fixed before the first number.
- `generate_sample.py` — draws the hand-read validity sample. It only
  generates; a reader sets every verdict.
- `sample-YYYY-MM-DD.jsonl` — one row per mutant: the base, the operator, the
  unified diff, `tool_fires`, and a `verdict` (`defect-present`,
  `not-applicable` or `invalid`) with a note.
- `run.py` — measures detection over the corpora, per rule × language × split,
  with Wilson 95% intervals; `--check` reproduces committed results.
- `FREEZE.md` — the measured binary and the generator commit.

## The generator

`realism-gate mutate` is a hidden, development-only subcommand. It parses the
source with the tool's own frontend, finds the assertion, baseline read or
fork in the trace, edits that expression's span, and then proves the mutant
parses and has the defect **structurally**. It records whether this build's
rule fires, but that is information, not a validity condition: detection is
measured separately with the frozen binary.

A base is eligible only when it contains at least one recognised test and
raises no finding for the target rule. A refusal is returned with a reason.

Operators: `drop-assertion` (RG08), `same-value-assertion` (RG09),
`drop-baseline` (RG10), `unpin-fork` (RG11). RG01-RG07 and Move have no
operators in this amendment; see the pre-registration.

## The sample (67 rows)

| Rule | Rows | Verdict |
|---|---:|---|
| RG08 | 30 | 30 defect-present |
| RG09 | 22 | 22 defect-present |
| RG10 | 5 | 2 defect-present (synthetic), 2 not-applicable, 1 invalid |
| RG11 | 10 | 10 defect-present |

RG10's corpus rows do not produce a defect-present mutant: the two TypeScript
candidates remove a before-read of an account the test funds first, which
RG10's documented funding exception covers, and the Solidity candidate
replaces a read that is not the one its directional assertion measures. Two
synthetic rows (a fixed, unfunded subject in Rust and TypeScript) do produce
the defect and the 1.5.7 binary reports it; they are in
`eval/recall/fixtures/` and marked as synthetic. The corpus-shape limit is
stated rather than hidden.

The plan asks for ten mutants per operator; RG09 has 22 across three
languages, RG10 has two defect-present synthetic rows. The shortfall is the
corpus shape, not a dropped sample: every eligible source the first 150 per
language offered was used.

## Results (aggregate split, 150 sources per language)

Measured 2026-12-02 with the frozen 1.5.7 binary and the generator above.
`results.json` / `results.md` are the committed output; `--check` reproduces
them.

| Rule | Language | Detected / valid | Wilson 95% |
|---|---|---:|---|
| RG08 | solidity | 27/27 | [0.875, 1.000] |
| RG08 | rust | 7/8 | count (n < 10) |
| RG08 | typescript | 22/22 | [0.851, 1.000] |
| RG09 | solidity | 2/2 | count (n < 10) |
| RG09 | rust | 40/44 | [0.788, 0.964] |
| RG09 | typescript | 15/22 | [0.473, 0.836] |
| RG10 | solidity | 0/1 | count (n < 10) |
| RG10 | rust / typescript | 0/0 | no eligible base |
| RG11 | solidity | 148/149 | [0.963, 0.999] |
| RG11 | rust / typescript | 0/0 | no eligible base |

- **RG09/TypeScript's lower bound is below the pre-registered 0.50**: seven
  of 22 valid same-value mutants are not reported. This is a false-negative
  lead, not a generator artifact (the sample's 22 RG09 rows are all
  defect-present).
- RG08/Rust misses one of eight; RG11/Solidity misses one of 149.
- RG10 has no corpus base that does not already trigger its funding
  exception, so no RG10 recall is claimed from the corpus. The two synthetic
  sample rows exist to show the operator and the detector agree on the shape.
- The split is aggregate (`--split all`). `results-heldout.*` is the held-out
  split of the same seed; it is reported separately below.

Held-out split (same seed, `sources` filtered by the split hash):

| Rule | Language | Detected / valid | Wilson 95% |
|---|---|---:|---|
| RG08 | solidity | 11/11 | [0.741, 1.000] |
| RG08 | rust | 3/3 | count (n < 10) |
| RG08 | typescript | 11/11 | [0.741, 1.000] |
| RG09 | solidity | 2/2 | count (n < 10) |
| RG09 | rust | 20/23 | [0.679, 0.955] |
| RG09 | typescript | 8/11 | [0.434, 0.903] |
| RG10 | all | 0/0 | no eligible base |
| RG11 | solidity | 70/71 | [0.924, 0.998] |

RG09/TypeScript's held-out lower bound (0.434) is below the pre-registered
0.50, so that cell fails the pre-registration and is reported as a failure.
RG10 has no held-out base.

## Reproduce

```sh
cargo build --release --locked
python eval/recall/generate_sample.py \
  --binary "$(pwd)/target/release/realism-gate" --per 10 \
  --out eval/recall/sample-2026-12-02.jsonl
python eval/recall/run.py --binary <frozen binary> \
  --out eval/recall/results.json --md eval/recall/results.md
```

The corpora are fetched by `eval/fetch.sh` into the gitignored `.corpus/`.
Nothing here is vendored.

## Limits

- One file at a time: a helper in another file is not inlined. Base
  eligibility uses the same boundary, so the comparison is consistent.
- No compilation: a mutant that parses and does not type-check still counts
  as valid. Compilation is left to the caller.
- The sample verdicts are one reader's (the implementing agent's), not a
  second human label.

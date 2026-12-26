# recall-mutation-v1

## Corrections (v2) — 2026-12-02

Added after the v2 review of the M1 run. The rest of this file is kept as the
historical record; these corrections supersede its claims.

- **This is a synthetic regression suite, not a recall measurement.** The 14
  cases were written for this harness. They were not sampled from real PoCs
  and were not generated from them, so `14/14` says that the harness and the
  rules agree on 14 cases the rules were written against. It is not an estimate
  of recall on unseen PoCs.
- **Every split label is in-sample.** The tuning/held-out assignment was
  computed from a seed, but all 14 cases were authored and executed in one
  pass and no rule code changed as a result, so neither half was held out.
  The word "held-out" is withdrawn from every row of `results.md`; do not cite
  those rows as held-out numbers.
- Keep this harness as a regression suite (renamed and labelled as such in
  `eval/v2/`); the v2 recall measurement generates mutants from real PoCs.

Mutation-recall harness. Each case is a **sound base** PoC and the same PoC
with exactly one defect injected. Validity = the base raised no finding for the
targeted rule (checked, not assumed); the mutant differs from the base only by
the injected edit.

Run and reproduce:

```bash
cargo +1.95.0-x86_64-pc-windows-gnu build --release --locked
python eval/recall-mutation-v1/run.py target/release/realism-gate.exe \
  eval/recall-mutation-v1/results.json eval/recall-mutation-v1/results.md
python eval/recall-mutation-v1/run.py target/release/realism-gate.exe \
  eval/recall-mutation-v1/results.json eval/recall-mutation-v1/results.md --check
```

`results.json` holds the manifest (case id, rule, language, operator, split,
base validity, detection) and the aggregates. `--check` fails if any of them
differs from the committed file.

## What the numbers are, and are not

- **In-sample.** The cases are synthetic and written for this harness; they
  resemble the fixtures the rules were written against. This is not held-out
  and not precision.
- The split is `int(sha256(seed|case_id)[:8], 16) % 100` (0-49 tuning, 50-99
  held-out). It is reported as assigned, but every case was executed in one
  pass and no rule code changed, so neither half was protected (see the
  pre-registration amendment).
- Only RG01-RG03 and RG04, RG06, RG08, RG09, RG10, RG11 are covered (14 cases),
  in the languages below; the declaration rules RG12-RG20 have no mutant. A
  `1/1` cell has a Wilson interval of `[0.21, 1.0]`: one mutant is not evidence
  of a rate.
- Validity checks the targeted rule only. A base can legitimately carry a
  different finding; that does not make it a bad base.

Numbers: see `results.md`.

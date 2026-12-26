# v2 mutation recall — real PoCs

Generator and results for C1, under `eval/v2/PREREGISTRATION.md`. The frozen
binary is the Windows GNU release built from `134d051`, sha256
`96ffbcf94a0524f1939d7bcf247e2cac3e7f15081399641214baffe4dd4d1fc7`.

```
python eval/v2/recall.py --binary <realism-gate.exe> \
  --out eval/v2/recall/results-tuning.json \
  --md eval/v2/recall/results-tuning.md --split tuning
python eval/v2/recall.py --binary <realism-gate.exe> \
  --out eval/v2/recall/results-heldout.json \
  --md eval/v2/recall/results-heldout.md --split held-out
```

Both runs use a seed assigned **per source file** before any mutant is
generated (`rg-v2-mutation-2026-12-02`, §2.1 of the pre-registration). A cell
is a real, sound PoC that the frozen binary did not flag for the targeted
rule; the operator injects that rule's defect. Validity is: the mutant parses
and the targeted rule fires. An operator result with no mutant for a source
does not count.

## Results (frozen binary)

Tuning (the half used to look for defects):

| Rule | Language | detected / valid | invalid | Wilson 95% |
|---|---|---:|---:|---|
| RG08 | solidity | 12 / 12 | 1 | [0.758, 1.000] |
| RG08 | rust | 11 / 11 | 66 | [0.741, 1.000] |
| RG08 | typescript | 7 / 7 | 19 | [0.646, 1.000] |
| RG08 | move | 0 / 0 | 0 | — |
| RG09 | solidity | 11 / 12 | 0 | [0.646, 0.985] |
| RG09 | rust | 12 / 12 | 0 | [0.758, 1.000] |
| RG09 | typescript | 10 / 12 | 0 | [0.552, 0.953] |
| RG10 | solidity | 5 / 12 | 0 | [0.193, 0.680] |
| RG10 | rust | 0 / 2 | 0 | [0.000, 0.658] |
| RG10 | typescript | 0 / 3 | 3 | [0.000, 0.561] |
| RG11 | solidity | 12 / 12 | 0 | [0.758, 1.000] |

Held-out (opened once, after tuning; no rule code changed):

| Rule | Language | detected / valid | invalid | Wilson 95% |
|---|---|---:|---:|---|
| RG08 | solidity | 12 / 12 | 0 | [0.758, 1.000] |
| RG08 | rust | 7 / 12 | 18 | [0.320, 0.807] |
| RG08 | typescript | 6 / 7 | 14 | [0.487, 0.974] |
| RG08 | move | 1 / 1 | 0 | [0.207, 1.000] |
| RG09 | solidity | 11 / 12 | 0 | [0.646, 0.985] |
| RG09 | rust | 8 / 12 | 0 | [0.391, 0.862] |
| RG09 | typescript | 9 / 12 | 0 | [0.468, 0.911] |
| RG10 | solidity | 7 / 12 | 0 | [0.320, 0.807] |
| RG10 | rust | 0 / 8 | 0 | [0.000, 0.324] |
| RG10 | typescript | 0 / 3 | 1 | [0.000, 0.561] |
| RG11 | solidity | 12 / 12 | 0 | [0.758, 1.000] |

Cells with fewer than 10 valid mutants (`RG08/move` tuning, `RG10/rust` and
`RG10/typescript`) are counts, not rates.

## Failure criteria

Per §5 of the pre-registration, a held-out cell whose Wilson **lower** bound
is below 0.50 is a failure of the round, reported and not repaired by changing
a rule's meaning. That holds for `RG08/rust`, `RG09/rust`, `RG09/typescript`,
`RG10/solidity`, `RG10/rust` and `RG10/typescript`. The cells with 10–12 valid
mutants cannot establish a lower bound of 0.50 with 12/12 either
([0.758, 1.0]), so individual small cells are weak evidence by construction;
the pooled picture is what the upper rows show.

## Misses, by cause (tuning)

- **RG09 (1 Solidity, 2 TypeScript):** the mutant is a genuine tautology but
  the rule reports nothing (`no-finding`). Cause (c), the rule's model lost
  the fact.
- **RG10 (7 misses):** six of the twelve tuning mutants keep a measurement
  read after the attack but raise no RG10 (`kept-read-no-finding`, cause (c));
  one loses the read entirely (`no-read-in-mutant`, cause (a), the operator's
  before-value choice).
- **RG08/RG11:** no tuning misses in the implemented cells.
- The generator records counts, not per-mutant diffs. The causes above are
  from a separate diagnostic over the same sources and are **model labels**.

## What this is not

- Not precision. Nothing here labels a finding as true or false on a real PoC.
- Not the synthetic suite. `eval/recall-mutation-v1/` remains a regression
  suite; it is not recall.
- Not every rule or language. Only the operators in §2.2 of the
  pre-registration are run; `RG01`–`RG07`, `RG12`–`RG20` and Move beyond RG08
  are not covered and are listed as not done.
- The invalid counts are large for `RG08/rust` (66) and `RG08/typescript`
  (19): deleting assertions from real test files often leaves an
  unparsable fragment (an assertion used as an expression, a closure, or a
  multi-line expectation chain). They are excluded, not counted as misses.

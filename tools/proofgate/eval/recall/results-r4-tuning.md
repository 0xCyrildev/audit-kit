# Mutation recall (structural mutants)

Seed `rg-recall-mutate-2026-12-02`; split **tuning**. Detection / valid; Wilson 95% where n >= 10, otherwise counts.

| Rule | Language | Detected / valid | 95% interval |
|---|---|---:|---|
| RG08 | solidity | 16/16 | [0.806, 1.000] |
| RG08 | rust | 4/4 | count (4 < 10) |
| RG08 | typescript | 20/20 | [0.839, 1.000] |
| RG09 | solidity | 0/0 | count (0 < 10) |
| RG09 | rust | 19/19 | [0.832, 1.000] |
| RG09 | typescript | 21/21 | [0.845, 1.000] |
| RG10 | solidity | 0/0 | count (0 < 10) |
| RG10 | rust | 0/0 | count (0 < 10) |
| RG10 | typescript | 0/0 | count (0 < 10) |
| RG11 | solidity | 78/78 | [0.953, 1.000] |
| RG11 | rust | 0/0 | count (0 < 10) |
| RG11 | typescript | 0/0 | count (0 < 10) |

Sources (after the R4 corpus filter): solidity 150 scanned of 948 eligible, rust 150 scanned of 464 eligible, typescript 150 scanned of 244 eligible.

Tests the tool does not read (never edited; RG09 scan, counted once per source scanned):
- rust: the test drives no Solana harness, so the tool does not read it: 12
- typescript: the tool reads this test as setup for the tests after it, not as a PoC: 80

Misses recorded: 0.

Reproduce with `python eval/recall/run.py --binary <binary> --out ... --md ...`.
The generator is `realism-gate mutate`; validity is structural and does
not consult the rule's verdict. The measured binary is the one passed in.

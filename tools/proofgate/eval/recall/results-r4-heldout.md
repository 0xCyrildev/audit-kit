# Mutation recall (structural mutants)

Seed `rg-recall-mutate-2026-12-02`; split **held-out**. Detection / valid; Wilson 95% where n >= 10, otherwise counts.

| Rule | Language | Detected / valid | 95% interval |
|---|---|---:|---|
| RG08 | solidity | 11/11 | [0.741, 1.000] |
| RG08 | rust | 3/3 | count (3 < 10) |
| RG08 | typescript | 23/23 | [0.857, 1.000] |
| RG09 | solidity | 2/2 | count (2 < 10) |
| RG09 | rust | 15/15 | [0.796, 1.000] |
| RG09 | typescript | 20/20 | [0.839, 1.000] |
| RG10 | solidity | 0/0 | count (0 < 10) |
| RG10 | rust | 0/0 | count (0 < 10) |
| RG10 | typescript | 0/0 | count (0 < 10) |
| RG11 | solidity | 69/69 | [0.947, 1.000] |
| RG11 | rust | 0/0 | count (0 < 10) |
| RG11 | typescript | 0/0 | count (0 < 10) |

Sources (after the R4 corpus filter): solidity 150 scanned of 948 eligible, rust 150 scanned of 464 eligible, typescript 150 scanned of 244 eligible.

Tests the tool does not read (never edited; RG09 scan, counted once per source scanned):
- rust: the test drives no Solana harness, so the tool does not read it: 5
- typescript: the tool reads this test as setup for the tests after it, not as a PoC: 259

Misses recorded: 0.

Reproduce with `python eval/recall/run.py --binary <binary> --out ... --md ...`.
The generator is `realism-gate mutate`; validity is structural and does
not consult the rule's verdict. The measured binary is the one passed in.

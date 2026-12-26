# Mutation recall (structural mutants)

Seed `rg-recall-mutate-2026-12-02`; split **all**. Detection / valid; Wilson 95% where n >= 10, otherwise counts.

| Rule | Language | Detected / valid | 95% interval |
|---|---|---:|---|
| RG08 | solidity | 27/27 | [0.875, 1.000] |
| RG08 | rust | 7/8 | count (8 < 10) |
| RG08 | typescript | 22/22 | [0.851, 1.000] |
| RG09 | solidity | 2/2 | count (2 < 10) |
| RG09 | rust | 40/44 | [0.788, 0.964] |
| RG09 | typescript | 15/22 | [0.473, 0.836] |
| RG10 | solidity | 0/1 | count (1 < 10) |
| RG10 | rust | 0/0 | count (0 < 10) |
| RG10 | typescript | 0/0 | count (0 < 10) |
| RG11 | solidity | 148/149 | [0.963, 0.999] |
| RG11 | rust | 0/0 | count (0 < 10) |
| RG11 | typescript | 0/0 | count (0 < 10) |

Reproduce with `python eval/recall/run.py --binary <binary> --out ... --md ...`.
The generator is `realism-gate mutate`; validity is structural and does
not consult the rule's verdict. The measured binary is the one passed in.

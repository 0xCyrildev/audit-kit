# Mutation recall (structural mutants)

Seed `rg-recall-mutate-2026-12-02`; split **held-out**. Detection / valid; Wilson 95% where n >= 10, otherwise counts.

| Rule | Language | Detected / valid | 95% interval |
|---|---|---:|---|
| RG08 | solidity | 11/11 | [0.741, 1.000] |
| RG08 | rust | 3/3 | count (3 < 10) |
| RG08 | typescript | 11/11 | [0.741, 1.000] |
| RG09 | solidity | 2/2 | count (2 < 10) |
| RG09 | rust | 20/23 | [0.679, 0.955] |
| RG09 | typescript | 8/11 | [0.434, 0.903] |
| RG10 | solidity | 0/0 | count (0 < 10) |
| RG10 | rust | 0/0 | count (0 < 10) |
| RG10 | typescript | 0/0 | count (0 < 10) |
| RG11 | solidity | 70/71 | [0.924, 0.998] |
| RG11 | rust | 0/0 | count (0 < 10) |
| RG11 | typescript | 0/0 | count (0 < 10) |

Reproduce with `python eval/recall/run.py --binary <binary> --out ... --md ...`.
The generator is `realism-gate mutate`; validity is structural and does
not consult the rule's verdict. The measured binary is the one passed in.

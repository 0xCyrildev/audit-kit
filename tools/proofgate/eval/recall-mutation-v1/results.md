# Mutation recall v1 (in-sample)

Seed `rg-m1-mutation-2026-12-01`. Binary sha256 `e404377fde9256c99cc0e27291a15f8af5ca90c55e5ddb78874c2a9011620e8a`.
Each case is a sound base and the same base with one injected defect. Validity = the base
raised no finding for the targeted rule. Recall = detected / valid mutants.

**In-sample:** the cases are synthetic shapes written for the harness, close to the
fixtures the rules were written against. Never quote this as held-out or as precision.

## By rule, language and split

| Rule | Language | Split | Recall [Wilson 95%] |
|---|---|---|---|
| RG01 | solidity | tuning | 1/1 = 100% [0.2065, 1.0] |
| RG02 | solidity | held-out | 1/1 = 100% [0.2065, 1.0] |
| RG03 | solidity | held-out | 1/1 = 100% [0.2065, 1.0] |
| RG04 | solidity | held-out | 1/1 = 100% [0.2065, 1.0] |
| RG04 | typescript | tuning | 1/1 = 100% [0.2065, 1.0] |
| RG06 | rust | tuning | 1/1 = 100% [0.2065, 1.0] |
| RG06 | solidity | held-out | 1/1 = 100% [0.2065, 1.0] |
| RG08 | solidity | held-out | 1/1 = 100% [0.2065, 1.0] |
| RG08 | typescript | held-out | 1/1 = 100% [0.2065, 1.0] |
| RG09 | solidity | held-out | 1/1 = 100% [0.2065, 1.0] |
| RG10 | rust | held-out | 1/1 = 100% [0.2065, 1.0] |
| RG10 | typescript | held-out | 1/1 = 100% [0.2065, 1.0] |
| RG10 | typescript | tuning | 1/1 = 100% [0.2065, 1.0] |
| RG11 | solidity | held-out | 1/1 = 100% [0.2065, 1.0] |

## By split

| Split | Recall |
|---|---|
| held-out | 10/10 = 100% [0.7225, 1.0] |
| tuning | 4/4 = 100% [0.5101, 1.0] |

## Cases

| Id | Rule | Language | Split | Base valid | Detected |
|---|---|---|---|---|---|
| sol-rg04-store | RG04 | solidity | held-out | yes | yes |
| sol-rg06-deal | RG06 | solidity | held-out | yes | yes |
| sol-rg09-tautology | RG09 | solidity | held-out | yes | yes |
| sol-rg11-unpinned | RG11 | solidity | held-out | yes | yes |
| sol-rg08-noassert | RG08 | solidity | held-out | yes | yes |
| rust-rg06-write | RG06 | rust | tuning | yes | yes |
| rust-rg10-nobaseline | RG10 | rust | held-out | yes | yes |
| ts-rg10-nobaseline | RG10 | typescript | tuning | yes | yes |
| ts-rg08-noassert | RG08 | typescript | held-out | yes | yes |
| ts-rg04-setaccount | RG04 | typescript | tuning | yes | yes |
| ts-rg10-renamed-setup-word | RG10 | typescript | held-out | yes | yes |
| sol-rg01-grant-attacker | RG01 | solidity | tuning | yes | yes |
| sol-rg02-prank-admin | RG02 | solidity | held-out | yes | yes |
| sol-rg03-deployer | RG03 | solidity | held-out | yes | yes |

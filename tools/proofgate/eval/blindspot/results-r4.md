# Blind-spot cases

| Kind | Language | Detected / n | Wilson 95% |
|---|---|---:|---|
| direct | solidity | 6/7 | [0.487, 0.974] |
| direct | rust | 4/5 | [0.376, 0.964] |
| direct | typescript | 4/5 | [0.376, 0.964] |
| direct | all | 14/17 | [0.59, 0.938] |
| blind | solidity | 6/7 | [0.487, 0.974] |
| blind | rust | 4/5 | [0.376, 0.964] |
| blind | typescript | 3/5 | [0.231, 0.882] |
| blind | all | 13/17 | [0.527, 0.904] |

Pairs: 17; informative (direct twin detected): 14; blind missed where direct hit: ['ts-rg02']; direct twin missed (fixture does not meet the documented trigger, no blind-spot inference): ['rs-rg04', 'sol-rg06', 'ts-rg04'].

| Case | Label | Detected | Rules fired | Tests read | Defect |
|---|---|:-:|---|---:|---|
| sol-rg04-direct | RG04 | yes | RG04,RG10 | 1 | writes the vault's storage slot directly |
| sol-rg04-blind | RG04 | yes | RG04,RG10 | 1 | writes the vault's storage slot through a Vm alias |
| sol-rg06-direct | RG06 | **no** | RG10 | 1 | sets the vault's own balance |
| sol-rg06-blind | RG06 | **no** | RG10 | 1 | sets the vault's own balance in a helper the exploit calls |
| sol-rg05-direct | RG05 | yes | RG05,RG10 | 1 | replaces the vault's deployed code |
| sol-rg05-blind | RG05 | yes | RG05,RG10 | 1 | replaces the vault's deployed code in a helper |
| sol-rg07-direct | RG07 | yes | RG07,RG10 | 1 | mocks the oracle's return value |
| sol-rg07-blind | RG07 | yes | RG07,RG10 | 1 | mocks the oracle's return value in a helper |
| sol-rg08-direct | RG08 | yes | RG08 | 1 | asserts nothing after the attack |
| sol-rg08-blind | RG08 | yes | RG08 | 1 | its only 'check' is a helper that logs and never reverts |
| sol-rg09-direct | RG09 | yes | RG09 | 1 | asserts a value equals itself |
| sol-rg09-blind | RG09 | yes | RG09 | 1 | its only assertion is a helper that compares a value with itself |
| sol-rg11-direct | RG11 | yes | RG10,RG11 | 1 | forks the chain without a block number |
| sol-rg11-blind | RG11 | yes | RG10,RG11 | 1 | forks the chain without a block number inside a helper |
| rs-rg08-direct | RG08 | yes | RG08 | 1 | sends the attack and asserts nothing |
| rs-rg08-blind | RG08 | yes | RG08 | 1 | its only 'check' is a helper that prints |
| rs-rg09-direct | RG09 | yes | RG09 | 1 | asserts a value equals itself |
| rs-rg09-blind | RG09 | yes | RG09 | 1 | its only assertion is a helper that compares a value with itself |
| rs-rg02-direct | RG02 | yes | RG02 | 1 | the exploit's setup transaction is signed by the admin |
| rs-rg02-blind | RG02 | yes | RG02 | 1 | the admin signs inside a wrapper the exploit calls |
| rs-rg04-direct | RG04 | **no** | - | 1 | overwrites the vault account's state with set_account |
| rs-rg04-blind | RG04 | **no** | - | 1 | overwrites the vault account's state in a helper |
| rs-rg11-direct | RG11 | yes | RG11 | 1 | reads accounts from a live cluster |
| rs-rg11-blind | RG11 | yes | RG11 | 1 | reads accounts from a live cluster through a helper |
| ts-rg08-direct | RG08 | yes | RG08 | 1 | sends the attack and asserts nothing |
| ts-rg08-blind | RG08 | yes | RG08 | 1 | its only 'check' is a helper that logs |
| ts-rg09-direct | RG09 | yes | RG09 | 1 | asserts a value equals itself |
| ts-rg09-blind | RG09 | yes | RG09 | 1 | its only assertion is a helper that compares a value with itself |
| ts-rg02-direct | RG02 | yes | RG02 | 1 | the setup transaction is signed by the admin |
| ts-rg02-blind | RG02 | **no** | - | 1 | the admin signs inside a wrapper the exploit calls |
| ts-rg11-direct | RG11 | yes | RG11 | 1 | reads accounts from a live cluster |
| ts-rg11-blind | RG11 | yes | RG11 | 1 | reads accounts from a live cluster through a helper |
| ts-rg04-direct | RG04 | **no** | - | 1 | overwrites the vault account's state with setAccount |
| ts-rg04-blind | RG04 | **no** | - | 1 | overwrites the vault account's state in a helper |

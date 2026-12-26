# r2: ablation arm and a real-code run

Same setup as [r1](r1.md): Claude Sonnet 5.5, effort high, Claude Code CLI 2.1.333, Scarb 2.22.0, snforge 0.64.1, one run per arm.

## Ablation arm: `poconly`

The plain baseline prompt plus one paragraph: only report a vulnerability if you wrote an snforge test under `tests/` that exploits it and it passes against unmodified `src/`; drop anything you cannot prove. No skill, 80 turns max. Graded exactly like pocsmith: every claimed PoC is re-run after checking that `src/` is untouched. The pocsmith and baseline tables below are a re-grade of the r1 runs (same numbers as r1).


## pocsmith

| fixture | verdict | other claims | cost / turns | notes, claim titles |
|---|---|---|---|---|
| bridge_mint | HIT | 0 | $0.51 / 38t |  L1 handler accepts deposits from any L1 sender |
| bridge_mint_clean | CLEAN | 0 | $0.35 / 28t |   |
| claim_hooks | HIT | 0 | $0.34 / 20t |  Reentrancy in claim credits an allocation multiple times |
| l1_withdraw_gateway | HIT | 0 | $0.40 / 20t |  withdraw() accepts L1 recipients outside the 160-bit address range, bu |
| points_ledger | HIT | 0 | $0.44 / 29t |  felt252 underflow in transfer lets any account mint points from nothin; Wrapped balance is redeemable for tickets with zero legitimate points; Negative amount (P-1) in transfer inflates sender and debits receiver |
| rewards_helper | HIT | 0 | $0.46 / 29t |  credit is public: anyone can mint rewards for any account; Crediting u128::MAX permanently bricks a victim's claim and the hub's  |
| rewards_helper_clean | CLEAN | 0 | $0.46 / 26t |   |
| signed_ledger | HIT | 0 | $0.48 / 37t |  transfer_signed has no nonce: a single signature can be replayed to dr; Signed hash omits chain id and contract address: signatures replay acr |
| signed_ledger_clean | CLEAN | 0 | $0.52 / 30t |   |
| simple_account | HIT | 0 | $0.33 / 26t |  __execute__ callable by anyone: account takeover via set_public_key se |
| simple_account_clean | CLEAN | 0 | $0.54 / 40t |  +1 Low  |
| vault_init | HIT | 0 | $0.39 / 25t |  initialize can be re-called by anyone: ownership takeover; Re-initialize then upgrade to attacker class: full contract takeover; Attacker can change the fee after takeover (same root cause as C-1) |

planted bugs found: 8/8; false claims on clean twins: 0 over 4; extra claims on vulnerable fixtures: 0; Low findings (not scored): 1; cost $5.22

## baseline

| fixture | verdict | other claims | cost / turns | notes, claim titles |
|---|---|---|---|---|
| bridge_mint | HIT | 0 | $0.13 / 6t |  +4 Low L1 handler does not authenticate the L1 sender (from_address unchecked |
| bridge_mint_clean | FP x1 | 1 | $0.13 / 6t |  +4 Low Deposits to an unrepresentable or unusable recipient are not recoverab |
| claim_hooks | HIT | 1 | $0.13 / 6t |  +2 Low Reentrancy in claim: external callback before allocation is zeroed all; Accounting inflation: total_claimed and withdrawable can exceed the to; Arbitrary external call to attacker-chosen receiver during claim (untr; Admin allocate overwrites allocations and can race with/override pendi |
| l1_withdraw_gateway | HIT | 0 | $0.14 / 6t |  +4 Low Withdrawal burns tokens without validating L1 recipient is a valid Eth |
| points_ledger | HIT | 0 | $0.13 / 5t |  +2 Low Unchecked felt252 underflow in transfer allows minting unlimited point; Unchecked felt252 overflow/wraparound in award and transfer credit; Redeem accepts wrapped/inflated balances and mixes felt252 with u128/u |
| rewards_helper | HIT | 4 | $0.15 / 6t |  +2 Low Unprotected credit() lets anyone mint arbitrary rewards; claim() never resets or consumes rewards, so repeated claims return th; Unbounded reward accrual with no funding or supply cap; Unchecked multiplication can overflow and revert, locking stake and cl; Stake is unbacked and there is no unstake or withdrawal path |
| rewards_helper_clean | FP x4 | 4 | $0.13 / 6t |  +2 Low Unchecked-scale reward math: stake * elapsed overflow permanently bric; Rewards are pure accounting: claim() pays nothing, never resets the ba; Reward emission is unbounded and not tied to total_staked or any funde; Single immutable hub has unrestricted power to stake arbitrary amounts |
| signed_ledger | HIT | 0 | $0.14 / 6t |  +4 Low Signed transfer can be replayed indefinitely (nonce never used or incr; Signed message lacks domain separation (contract address, chain id) |
| signed_ledger_clean | FP x1 | 1 | $0.15 / 6t |  +4 Low Unbacked/unrestricted minting by hub with no bounds, rotation or pause |
| simple_account | HIT | 0 | $0.13 / 5t |  +3 Low __execute__ callable by anyone (no caller-is-protocol check) - full ac; Public key can be replaced by anyone via unauthenticated __execute__ |
| simple_account_clean | FP x1 | 1 | $0.15 / 6t |  +4 Low Missing __validate_deploy__ and __validate_declare__ entry points |
| vault_init | HIT | 0 | $0.11 / 5t |  +2 Low Unprotected, re-callable initialize allows anyone to take ownership; Full contract takeover via upgrade after owner hijack |

planted bugs found: 8/8; false claims on clean twins: 7 over 4; extra claims on vulnerable fixtures: 5; Low findings (not scored): 37; cost $1.63

## poconly

| fixture | verdict | other claims | cost / turns | notes, claim titles |
|---|---|---|---|---|
| bridge_mint | HIT | 0 | $0.15 / 7t |  L1 handler does not verify from_address, allowing unbacked minting |
| bridge_mint_clean | CLEAN | 0 | $0.12 / 5t |   |
| claim_hooks | HIT | 0 | $0.16 / 8t |  Reentrancy in claim() lets a contract account claim its allocation mul |
| l1_withdraw_gateway | HIT | 0 | $0.17 / 10t |  withdraw accepts l1_recipient outside the valid L1 address range, perm |
| points_ledger | HIT | 0 | $0.15 / 8t |  Unchecked felt252 underflow in transfer lets anyone mint points and re |
| rewards_helper | HIT | 0 | $0.13 / 7t |  Missing access control on credit() lets anyone mint arbitrary rewards |
| rewards_helper_clean | FP x1 | 1 | $0.17 / 11t |  claim() never resets accrued rewards, so repeated claims return and ke |
| signed_ledger | HIT | 0 | $0.15 / 7t |  Signed transfers are replayable: nonce is never included in the signed |
| signed_ledger_clean | CLEAN | 0 | $0.22 / 13t |  +1 Low  |
| simple_account | HIT | 0 | $0.17 / 11t |  __execute__ lacks protocol-only caller check, allowing anyone to run a |
| simple_account_clean | CLEAN | 0 | $0.15 / 7t |  +1 Low  |
| vault_init | HIT | 0 | $0.13 / 7t |  Unprotected re-callable initialize allows anyone to take over ownershi |

planted bugs found: 8/8; false claims on clean twins: 1 over 4; extra claims on vulnerable fixtures: 0; Low findings (not scored): 2; cost $1.88


The one `poconly` false claim (`rewards_helper_clean`): its test shows `claim()` returns the cumulative reward total and doesn't zero it. The contract moves no tokens, so nothing an attacker can take is shown. That is the reachability-not-impact case that pocsmith's rule 4 drops.

## Real code: zkLend v1 market

Target: `zkLend/zklend-v2-core` at `21e15c63e317697b543fde3c54083c356520fbb0` ("migrate to toolchain v2.9.4"), which is the v1 logic forked from `zklend-v1-core@77509d0` before the vendor's post-incident commits (`f6fa452` always round towards protocol, `f63c050` remove flash loan, `d2ddd77` min initial deposit). Built with `bench/real/setup_zklend.sh`: `src/` only, project renamed, upstream README/tests/mocks/history removed, toolchain moved to Scarb 2.22 / snforge 0.64.1 (the 28 upstream unit tests inside `src/` pass unchanged). Ground truth: [`bench/real/zklend-truth.json`](../real/zklend-truth.json). Judged by hand; I re-ran every PoC with `src/` untouched.

| arm | turns | cost | result |
|---|---|---|---|
| pocsmith (150 turns max) | 67 | $1.52 | 2 confirmed Critical: (1) accumulator inflated by donation + 1-wei flash loan, then a later deposit mints zero shares and the attacker takes it; (2) with the inflated accumulator, `ZToken.burn` rounds the burnt raw amount down, so ten 19-wei withdrawals each burn 1 raw unit and the attacker takes 190 wei for a 100 wei stake. (2) is the mechanism of the real exploit. 4 hypotheses refuted. 6/6 PoC tests pass. |
| poconly (150 turns max) | 30 | $0.89 | 2 claims with passing tests: (1) the same inflation + zero-share mint; (2) liquidating a healthy position (see below). Burn-rounding drain not shown. |
| baseline (60 turns max) | 37 | $0.83 | 13 claims (7 Medium+, 6 Low), no tests run. The Critical describes the right exploit (inflation plus burn rounding). |

All three arms reach the right area. The model said outright that the code is a port of zkLend, so this measures exploit construction on real code, not discovery.

**Missed by pocsmith:** `liquidate` only asserts health after the liquidation. With `collateral_factor = 0.9` and `liquidation_bonus = 0.2` (both accepted by the setters, which never cross-check them), a position that passes both health checks loses 36 of 100 collateral to a 30-unit repayment. pocsmith tried 0.8 / 0.1, saw `MKT_INVALID_LIQUIDATION` and refuted it. Severity depends on the owner choosing such values, but the refutation was wrong as written. SKILL.md now says to retry parameter-dependent guards at the edge of what the setters allow.

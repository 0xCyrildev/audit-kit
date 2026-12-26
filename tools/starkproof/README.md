# cairo-pocsmith

An agent skill for auditing Cairo / Starknet contracts that only reports a bug once a Starknet Foundry test has exploited it.

Most AI audit passes hand you a list of plausible findings, and you spend the next hour working out which ones are real. pocsmith turns every suspicion into an attacker test (`snforge`) against the unmodified source. If the exploit test passes, the finding is confirmed and the test is the reproduction. If the contract's own guard stops it, the finding is refuted and the guard is quoted with `file:line`. Anything snforge can't model is marked unproven, along with what's missing.

It works on its own, or as a filter behind another auditor: give it someone else's report and it will try to prove or refute each item.

## What's in it

```
skills/cairo-pocsmith/
  SKILL.md                      workflow: map -> hypotheses -> prove -> report
  references/attack-vectors.md  Cairo/Starknet bug classes and how to prove each
  references/snforge-cookbook.md  verified snforge 0.64 snippets for attacker PoCs, plus pitfalls
  references/report-format.md   markdown + JSON report layout
  templates/poc_template.cairo  starting point for a PoC test
  scripts/prove.sh              runs one PoC, prints PASS / FAIL <reason> / BUILD_ERROR / NO_MATCH
bench/                          12 small fixtures, reference exploits, runner and grader
```

Some of the Starknet-specific things it checks for:

- `felt252` arithmetic that wraps instead of reverting, and felt division that isn't integer division
- helpers that ended up in an `#[abi(embed_v0)]` impl, which makes them public entrypoints
- re-callable `initialize`, unguarded `replace_class_syscall`
- account contracts whose `__execute__` doesn't require the zero (protocol) caller
- `#[l1_handler]`s that never check `from_address`
- L2 -> L1 withdrawals to felts that aren't valid 160-bit Ethereum addresses
- signed actions without a nonce, chain id or contract address in the hash
- callbacks into attacker contracts before state is updated

The snforge cookbook also lists the cheatcode mistakes that give wrong verdicts. For example, `start_cheat_caller_address` leaks into a contract's calls to itself, so a real account-takeover PoC fails for the wrong reason unless you use `CheatSpan::TargetCalls(1)`.

## Install

Requirements: [Scarb](https://docs.swmansion.com/scarb/) and [Starknet Foundry](https://foundry-rs.github.io/starknet-foundry/) (`snforge`). The cookbook was verified on Scarb 2.22 / snforge 0.64.1.

Claude Code:

```bash
git clone https://github.com/itsolaph/cairo-pocsmith
cp -r cairo-pocsmith/skills/cairo-pocsmith ~/.claude/skills/
```

Other agents that read `SKILL.md` folders (Codex, Cursor, and so on) can use the same directory.

Then, from a Scarb package:

```
Audit this package with the cairo-pocsmith skill.
```

or, to triage another report:

```
Use cairo-pocsmith to prove or refute every finding in audit/report.md.
```

Output: `pocsmith-report.md`, `pocsmith-report.json`, and the PoC tests in `tests/pocsmith/`. `src/` is never edited.

## Benchmark

`bench/` holds 12 small Scarb packages: 8 with a planted bug and 4 "clean twins" where that bug is fixed. Each one has a reference exploit in `bench/truth/` and `bench/verify_truth.py` checks that the exploit passes on every vulnerable fixture and fails on every clean twin. That check passes 12/12.

One run, Claude Sonnet 5.5 at high effort, same tools for every arm. Three arms:

- **pocsmith**: the skill.
- **plain prompt**: "audit this package and report every vulnerability", no skill.
- **prove-it prompt** (ablation): the plain prompt plus one paragraph saying "only report it if you wrote an snforge test that exploits it and the test passes against unmodified `src/`". No skill.

| | pocsmith | plain prompt | prove-it prompt |
|---|---|---|---|
| planted bugs found | 8/8 | 8/8 | 8/8 |
| Medium+ claims on the 4 clean twins | 0 | 7 | 1 |
| extra Medium+ claims on vulnerable fixtures | 0 | 5 | 0 |
| Low findings reported | 1 | 37 | 2 |
| claims with a passing exploit test | all | none | all |
| cost | $5.22 | $1.63 | $1.88 |

The grader re-runs every claimed PoC against an untouched `src/` (it checks `git diff` first). Per-fixture tables are in [bench/results/r1.md](bench/results/r1.md) and [bench/results/r2-ablation-and-real.md](bench/results/r2-ablation-and-real.md).

What this shows, and what it doesn't:

- On bugs this obvious, a plain prompt finds them too. The difference is noise: 12 Medium+ claims that aren't exploitable bugs, plus 37 Low notes.
- **Most of that gain comes from the rule, not the skill.** One paragraph asking for a passing exploit test cut false claims from 12 to 1, at about a third of pocsmith's cost. If you only want less noise, start there. The prove-it arm's one false claim was a test that showed `claim()` returns a cumulative total but no tokens moving, which is reachability rather than impact; pocsmith's impact rule is written to drop exactly that.
- What the skill adds on top: the Cairo-specific attack catalogue, the cheatcode pitfalls that cause wrong verdicts, refutations with the guard quoted, and a report format meant for triaging other people's findings. Whether that is worth 3x the cost on fixtures this small, this benchmark doesn't show.
- I wrote the fixtures myself, and `attack-vectors.md` covers their bug classes, so they are not a blind test of recall. They test whether the prove-or-drop loop holds.

## Real code: zkLend

The fixtures are small, so all three arms were also run on the zkLend v1 money market (about 8k lines of Cairo), the code behind the [February 2025 exploit](https://blocksec.com/blog/zklend-exploit-post-mortem-unraveling-the-details-and-clarifying-misunderstandings-of-the-10m-flash-loan-attack) (about $9.5M). The target is `zkLend/zklend-v2-core` at `21e15c6`: the v1 logic ported to a newer toolchain, before the vendor's fixes (rounding towards the protocol, flash loan removed, minimum first deposit). [`bench/real/setup_zklend.sh`](bench/real/setup_zklend.sh) fetches it, renames the project, and drops the README, history, tests and mocks. The code is BUSL-1.1, so it is fetched, not copied into this repo.

| | pocsmith | plain prompt | prove-it prompt |
|---|---|---|---|
| exploit path proven | accumulator inflation via flash-loan donation, then **both** zero-share mint theft and the burn-rounding drain used in the real attack | named in text, nothing run | inflation and zero-share mint theft; burn-rounding drain not shown |
| other claims | 0 confirmed, 4 refuted | 12 (Medium and Low), none tested | 1 (see below) |
| cost | $1.52 | $0.83 | $0.89 |

Two caveats:

- **This is not a blind test.** The exploit is public and the model recognised the code ("a port of the zkLend money market"). The renaming doesn't hide that. The run shows pocsmith can build working multi-step exploits on real, unfamiliar-sized code, not that it would have found the bug first.
- **pocsmith refuted something it shouldn't have.** The prove-it arm showed that a healthy position can be liquidated when the owner sets `collateral_factor × (1 + liquidation_bonus) > 1`, because `liquidate` only checks health after the fact and the setters never cross-check those two values. pocsmith tested one realistic parameter set, saw the guard hold and refuted it. The skill now says to retry at the edge of what the setters allow before refuting a parameter-dependent guard.

To reproduce it:

```bash
python3 bench/verify_truth.py
python3 bench/run_bench.py pocsmith runs/
python3 bench/run_bench.py baseline runs/
python3 bench/run_bench.py poconly runs/
python3 bench/grade.py runs/
```

`run_bench.py` calls the `claude` CLI. Set `BENCH_MODEL` / `BENCH_EFFORT` to change the model. For the zkLend run: `bash bench/real/setup_zklend.sh realfix/lendco`, then `BENCH_FIXTURES=realfix BENCH_MAX_TURNS=150 python3 bench/run_bench.py pocsmith realruns/` (60 turns for `baseline`).

## Pairing with a scanner

[keep-starknet-strange/starknet-skills](https://github.com/keep-starknet-strange/starknet-skills) ships `cairo-auditor`, a broad Cairo review skill. One way to use the two together is to run it first for coverage, then hand its report to pocsmith so only the findings that can be reproduced make it into your write-up.

## Credits

- [Starknet Foundry](https://github.com/foundry-rs/starknet-foundry) (Software Mansion, MIT / Apache-2.0) for `snforge` and the cheatcodes every PoC uses.
- [OpenZeppelin Contracts for Cairo](https://github.com/OpenZeppelin/cairo-contracts) (MIT): the account `__execute__` zero-caller check and the initializer patterns follow its implementations.
- The map -> hypotheses -> prove structure is inspired by the multi-pass audit skills in [pashov/skills](https://github.com/pashov/skills).

## License

MIT

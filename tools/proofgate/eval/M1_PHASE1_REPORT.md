# M1 Phase 1 report — deeper tests, fixes, merge

Written 2026-12-01 by the implementing agent. This is the Phase 1 report the
brief asks for ("After Phase 1: a short Phase 1 report before starting Phase
2"). It reports what was done and, plainly, what was not.

Base: `main` at `a903ab0`. Work was done on branches from that commit.

> **Update.** D2 (section 2) was fixed after this report in `597012a`: RG02 now
> reads a same-file helper contract's body. The Phase 1 table below is left as
> the Phase 1 snapshot; `eval/M1_REPORT.md` has the current state.

## 1. PRs

| PR | Branch | Title | Status |
|---|---|---|---|
| [#66](https://github.com/KhomDev/realism-gate/pull/66) | `m1/abis-alias-rg02` | `fix(model): report RG02 for a privileged prank aliased through abi.encode/decode` | **merged** as `68e907a` (rebase) after all 22 checks passed |

No other code PR was opened. #66 contains one defect fix and the metamorphic
test suite.

## 2. Defects found

| # | Class | How found | Fixed | Test |
|---|---|---|---|---|
| D1 | (c) false negative | The brief's adversarial list plus the existing `#[ignore]`d case in `tests/adversarial.rs` | Yes, in #66 | `privileged_address_round_tripped_through_abi_encode_decode` (was ignored), unit test `abi_wrappers_are_peeled_to_the_identity_they_carry` |
| D2 | (c) false negative, **not fixed** | Existing `#[ignore]`d case | No — maintainer decision | `privileged_address_aliased_through_a_helper_contract` stays ignored |

### D1 — RG02 silent on an ABI-wrapped privileged prank

`address who = abi.decode(abi.encode(admin), (address)); vm.prank(who);`
produced no RG02; only RG08 fired. `rg_model::identity::privileged_depth`
followed `who = admin` but not the ABI wrapper around the same value. The
identity follow now peels `abi.encode(x)`, `abi.encodePacked(x)` and
`abi.decode(x, (T))`; a call that combines several values (`abi.encode(a, b)`)
is left alone. RG02's documented meaning ("a prank to a role, a protocol
contract, or a hard-coded address") makes the old result wrong, so this is a
clean (c) fix and changes no rule meaning, severity, default or flag.

### D2 — RG02 silent when the prank is inside a deployed helper contract

`Operator.act()` does `vm.prank(owner); vault.setFee(0);` and the test calls
`op.act()`. Only RG08 fires. Tracing into a separately deployed contract's
body is the architecture's explicit boundary ("Trace … must never follow
external contracts' code", `ARCHITECTURE.md`), so fixing it would change what
the trace is. Listed as a maintainer decision in section 5; the test stays
ignored with its reason.

## 3. Numbers

No precision, recall or corpus number was produced in Phase 1; Phase 1 is
tests and fixes. What can be reproduced:

| Measure | Value | Command |
|---|---|---|
| Metamorphic relations over `tests/fixtures/bad/` (comment, blank-line, test-function, local, helper) | 7/7 relations hold; 0 violations | `cargo +1.95.0-x86_64-pc-windows-gnu test --test metamorphic` |
| Adversarial suite | 17 passed, 1 ignored (D2) | `cargo +1.95.0-x86_64-pc-windows-gnu test --test adversarial` |
| Golden manifest | 2/2 cases byte-identical | `cargo +1.95.0-x86_64-pc-windows-gnu test --test golden` |
| Rules / phase identity / F1 binding | 54 + 13 + 19 passed | `cargo test --test rules --test phase_identity --test f1_binding` |
| Local gate: fmt, clippy `-D warnings`, hygiene | pass | see §4 |

These are counts of tests, not k/n precision estimates, so a Wilson interval
does not apply. The metamorphic "violation rate" is 0/7 relations on the
committed fixtures; it is **in-sample** (the fixtures are part of the tree) and
says nothing about the corpora, which were not sampled (see §6).

## 4. Gate run

Run in this checkout with
`cargo +1.95.0-x86_64-pc-windows-gnu` (1.95.0):

- `fmt --all -- --check` — pass.
- `clippy --locked --all-targets --all-features -- -D warnings` — pass
  (51 s, no warnings).
- `python scripts/check_hygiene.py` — pass.
- Targeted test suites above — pass.
- The full test matrix passed locally in two passes (the first full run was
  interrupted by the host console at ~4m23s; the remaining suites were then
  run explicitly), `cargo test --locked`, exit 0: lib and every integration
  binary, including `mcp_stdio`, `move_lang`, `options`, `p1c_fixes`,
  `phase_identity`, `plugin`, `plugin_directory`, `precision_floor`,
  `properties`, `review`, `schema`, `security`, `typescript` and
  `verify_fix_*`. No test failed and no suite was skipped.

## 5. Open maintainer decisions

1. **D2, helper-contract RG02.** For: a privileged prank in a helper the test
   calls hides the exploit, the same way the `abi` case did. Against: the trace
   deliberately never follows an external contract's body; following it would
   make the trace depend on a deployed copy's code, which is the protocol
   under review's job. Needs the maintainer to choose a side.
2. **The recorded 1.5.x decisions stand and were not touched:** RG04 does not
   report a state write placed right after a `fund_*`-named step; RG01 (exploit
   grant) and RG03 (wallet-admin `pause`) still fire under the pre-registered
   `tests/f1_binding.rs`. No code was changed for them.

## 6. What was not done or could not be verified

- **No merge at first draft.** #66 was open when this report was first
  written; it was merged as `68e907a` after all 22 checks passed.
- **Phase 2 was not measured.** No mutation-recall run, no end-to-end corpus
  run, no invariance sampling over corpora. `eval/M1_PREREGISTRATION.md`
  records the plan and the frozen commit; no held-out result exists.
- **The full test suite** now passes locally (`cargo test --locked`, exit 0);
  the first full run was interrupted by the host console at ~4m23s and the
  remaining suites were re-run explicitly (see §4). No suite was skipped.
- **No new corpora** were added.
- **The fuzz seed corpus was not extended** with the brief's adversarial shapes;
  `fuzz/corpus/*` is unchanged.
- **The private outcome study (2.4) was not run.** Its feasibility probe is
  kept in a private directory outside this repository. The headline: 2 ledger
  rows link exactly and 29 probably, below the brief's threshold of about 30
  exact, so the study is not started.
- The fix is proven on the adversarial fixture and the unit test; it is not
  proven on a corpus. No corpus was sampled for this shape.

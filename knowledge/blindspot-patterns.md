# AI & developer blindspot detection patterns

These are the classes of bugs that static analyzers, fuzzers, and the original
developers systematically MISS. They are deliberately subtle: the code looks
correct, tests pass, and the invariant "seems" to hold. The hunter must look
for them explicitly — they are not found by coverage alone.

Each entry: blindspot, why AI/devs miss it, detection signal, first check.

## 1. Silent saturation / truncation that preserves the invariant *almost* everywhere
- Why missed: the clamp never triggers in tests (amounts are small); the
  invariant holds until a large input hits the boundary.
- Detection signal: `uint128(x)`, `uint96(x)`, `uint168(x)`, `min(x, cap)`,
  `r = min(r, c)` clamps, `x / d` where remainder is dropped, `+=` into a
  narrowed slot.
- First check: every downcast and every saturating add — can a realistic input
  reach the boundary? Does the dropped remainder break the invariant in the
  *other* direction (e.g. owed under-credited while paidOut still counts)?

## 2. Cross-contract state ordering (write A before B; B assumes A happened)
- Why missed: each contract is audited in isolation; the order of two external
  calls is not part of either contract's invariant.
- Detection signal: `PayoutLib.send(...)` then `IStakeLedger(STAKING).inject()`
  with no call between; `mint` then `allocate`; `applySettlement` writes
  `m.reserved = 0` after caps are checked.
- First check: every sequence of two+ cross-contract mutations — is there a
  window where one side's state reflects an action the other side hasn't
  applied yet? Can the ordering be forced by a caller (frontrun between the
  two calls)?

## 3. Lazy-update machinery with a stale cursor
- Why missed: the sync is "obviously" correct because it advances unconditionally;
  nobody checks what happens when the accumulator is empty at sync time.
- Detection signal: `if (t > tG) { m.G = _gAt(...); m.tG = t; }` — syncs only
  when time advanced; `tI`/`GI` pairs per option.
- First check: can `t == tG` while the market is empty (totalPrincipal == 0),
  then a buy-in syncs `G` with a stale `tG` from long ago? Does `_gAt` divide
  by zero when totalPrincipal == 0?

## 4. One-shot gates that become permanent (applied == true, reserved == 0)
- Why missed: the gate is tested once in the happy path; nobody tests calling
  the settlement twice, or calling a dependent function after the gate cleared.
- Detection signal: `if (m.applied) revert AlreadyApplied();` then `m.applied =
  true; m.reserved = 0;` — after this, `mintSum > r` reverts forever because
  r == 0.
- First check: every one-shot flag — is there any path that needs it to be
  true *after* it's cleared? Does `applySettlement` being called twice (or a
  failed midway call) brick the market?

## 5. Permissions that look bounded but aren't (permissionless inject, unbounded commit)
- Why missed: the function has a cap, so it's "safe" — but the cap refills or
  the caller can split across many txs.
- Detection signal: `inject` is permissionless; `_payRewardG` bounded by
  `injected`; `commit`/`commitMany` permissionless; `classifyBallots`
  permissionless with `maxClassify` budget.
- First check: can a permissionless function be called repeatedly to exhaust
  a budget, starve a queue, or force a revert that blocks a dependent path?
- Example: `maxClassify` budget exhausted → `ClassifyFirst()` revert blocks
  escrow/stake operations.

## 6. Bitmap / bit-packed claim status collisions
- Why missed: each bit is tested in isolation; nobody checks two kinds sharing
  a slot, or a shift beyond the word width.
- Detection signal: `claimed[mid][user] |= 1`, `|= 2`, `|= 4`, `|= 8`,
  `refClaimed[mid][pid] |= (1 << it.a)` with `it.a <= 254`.
- First check: are the bit positions disjoint across kinds? Can `it.a >= 256`
  shift out of range? Can a position claim (bit 0) collide with pid-0 refund
  bits? Does `already` ever read the wrong bit for the kind?

## 7. Width casts that fit "in practice" per the docs but not at the boundary
- Why missed: the known-issues doc proves the bound with conservative math;
  nobody tests the exact boundary value where the downcast truncates.
- Detection signal: `uint160 T`, `uint168 efroz`, `uint96 bucket`, `uint128 W`,
  `uint40 t` with comments like "bounded by CAP; 2^124 unreachable in practice".
- First check: compute the *exact* maximum of each packed field at CAP. Does
  `o.W * tv` overflow uint128 before the cast? Does `uint256(o.W) * _tNow(m, o)`
  fit uint160? What is the largest `elapsed * 1e36` before the uint160 cast?

## 8. Empty-collection edge that divides by zero
- Why missed: every test seeds at least one position/option; the empty case is
  "obviously" unreachable because a market needs buy-ins.
- Detection signal: `b = x.M - x.W; if (b == 0) ... else { ratio = M / (M - h);
  ... }` — guards on `b == 0` but not `M - h == 0` when `b != 0`; `d == 0`
  branches in accrual.
- First check: can `h == M` (exiting the entire principal) while `b != 0`?
  Does `M - h == 0` divide? Can `totalPrincipal == 0` at sync (`d == 0`)?

## 9. Oracle-down does not revert — but settlement assumes a reservation
- Why missed: `_usd` returning 0 is "by design" (reserve no UNRIG), but
  `applySettlement` requires `mintSum <= reserved`; if reserved == 0 because
  all buy-ins happened while the oracle was down, settlement bricks.
- Detection signal: `req = 10 * _usd(...)`; `got = reserve(req)` (shortfall
  doesn't revert); `mint = reserved - wBucket` (checked subtraction).
- First check: if every buy-in in a market had `got == 0` (oracle down), is
  `mint == 0` and does settlement still succeed? Does `wBucket > reserved`
  panic?

## 10. One-key-per-period registration making a window "structurally unreachable"
- Why missed: the dev proved `nBallots == 0` gate limits keys to 33 < 35
  window, so `KeyWindowTooNarrow` "can't fire" — but the proof assumes one
  registration per (voter, mid).
- Detection signal: `_register` guarded by `first = b.state == 0`, state never
  returns to 0.
- First check: can the same `(voter, mid)` re-enter state 0? Can `nBallots`
  exceed the bucket array size? Does `minPendingR` interact with `_scanStart`
  to skip a matured key permanently?

## 11. "Works in tests" fuzz budget too small for the boundary
- Why missed: invariant profile runs=24 depth=60 never reaches the commit->
  reveal->
- classify sequence that triggers the bug; the bug needs ~70+ steps.
- Detection signal: `[profile.default.invariant] runs = 24, depth = 60` while
  the property needs a longer chain.
- First check: run the invariant with depth >= 200. Does a longer sequence
  break `Σ owed + paidOut <= injected`?

## 12. View functions that disagree with state-changing paths
- Why missed: the view (`claimInputs`, `settleInputs`, `quoteBuyIn`) duplicates
  the write-path math; a rounding difference silently mis-prices claims.
- Detection signal: `quoteBuyIn` computes `snap = _snapAt` identically to
  `_buyInWrite`; `settleInputs` reads `wWeight = W * tNow - D` the same as
  `_computeOption`.
- First check: differential-test view vs write on the same state — do they ever
  disagree? Is `previewClaim` identical to `claim`?

## 13. The "known-issues" doc is treated as exclusion, not a roadmap
- Why missed: behaviors listed in known-issues.md are excluded from the bounty,
  so nobody hunts their *interactions* with in-scope code.
- Detection signal: known-issues §5.x widths/rounding, §8.1 report-before-108h,
  promoter math 2.16-2.18 — all "documented, excluded".
- First check: take each known-issue and ask "does combining it with an
  in-scope path create a boundary violation the doc didn't consider?" (e.g.
  rounding dust + CAPACITY panic + fee split.)

## 14. Unreachable-by-construction claims that were never actually proven
- Why missed: the comment says "structurally unreachable" but the proof was
  hand-traced, not executed against the deployed bytecode.
- Detection signal: comments like "not checked" (U0/periodAgg cross-contract
  key consistency), "safe direction" (pro-rata reduction rounds up).
- First check: verify the cross-contract key consistency on-chain (U0 on
  Voting/Ledger/Fund — must match). Re-derive every "safe direction" claim
  against storage layout, not comments.

The hunter treats each blindspot as a hypothesis: find the code shape, write a
PoC under /tmp/opencode that violates the boundary, promote only on CONFIRMED.

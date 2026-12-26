# Zaevlad/audit-findings-dataset distilled patterns (23,625 findings)

Schema: id, file_name, bug_title, bug_desc, bug_poc, bug_rec, bug_sev,
bug_sev_raw, bug_weight, bug_full. One train split, 23,625 rows, ~35 MB
download, ~112 MB expanded. Sources are manual audit submissions (titles carry
"Submitted by <name>"). Severity: Critical / High / Medium / Low with raw
labels and a float weight (0-1, higher = more severe).

Repeatable root-cause patterns (each = invariant break + detection signal +
first check):

## A. Hard-coded monetary constants / insufficient configurability
- Invariant broken: a fee/limit/price is baked for one token/asset and applied
  to all, so non-conforming assets pay dust or are over-charged.
- Detection signal: a literal like `1e7` used as a max fee across settlement
  tokens with different decimals; no per-token mapping, no update function.
- First check: every fixed-fee/max/min constant — is it token-aware? Can it be
  updated? Is there a mapping token->value missing?
- Example: ExecutionFeeHandler max fee 1e7 (USDC decimals) charged for any
  ERC20 settlement token → dust fee for non-USDC tokens.

## B. Missing ordering dependency / stale data
- Invariant broken: calculation B reads accumulator X that routine A is
  supposed to refresh first; B is invoked without A.
- Detection signal: two functions touching the same "max/accumulator" state
  where the caller skips the refresh step.
- First check: reward/accrual paths — is the latest earning/commission pulled
  before the factor is computed?
- Example: _reCalFs called from dctStake without shareCommission first → stale
  _maxEarningOf → wrong fs factor → under/over-allocated staking power.

## C. Insufficient argument validation (membership)
- Invariant broken: an address/token is assumed to belong to a pair/pool but
  never verified.
- Detection signal: `if (tokenA == token0) ... else` treats everything !=
  token0 as token1; no revert when tokenA is neither.
- First check: every function taking a token/pair/pool address — is it validated
  as a member before use in math?
- Example: FireBirdRouter::getFactoryReserveAndWeights returns wrong reserves
  when tokenA is neither token0 nor token1.

## D. Checks-effects-interactions / reentrancy
- Invariant broken: external call before state update lets a re-entered call
  see stale accounting.
- Detection signal: safeTransferFrom / external call before _raised /
  _balanceOf updates; no nonReentrant.
- First check: state-writing function that calls an external contract first —
  can that contract re-enter and double-credit?
- Example: Pool::invest transfers then updates _raised/_balanceOf.

## E. Deflationary / fee-on-transfer token accounting mismatch
- Invariant broken: bookkeeping credits the full `amount` but the token
  deducts a fee on transfer.
- Detection signal: safeTransferFrom followed by internal credit of the full
  parameter, no pre/post balance-delta measurement.
- First check: does the pool accept arbitrary ERC20? Is credit derived from the
  call parameter rather than the actual delta?
- Example: Formless Pool invest/withdraw with safeTransfer; deflationary token
  leaves pool with less than recorded.

## F. Insufficient balance validation / over-withdrawal
- Invariant broken: an amount derived from caller input isn't capped to actual
  reserves.
- Detection signal: `amount = exact` even when exact > _raisedBalance; then
  transfer of amount reverts or drains incorrectly.
- First check: every outgoing transfer — is amount <= available balance
  enforced?
- Example: IDO Pool::withdraw with oversized `exact` → transfer reverts, funds
  stuck.

## G. Slippage / minimum-return not enforced (front-running)
- Invariant broken: a quoted return is forwarded but never asserted on output.
- Detection signal: quoteX() → burnX/swapX(quotedReturn) with no
  `require(actual >= quoted)` on the receiving side.
- First check: quote-then-act sequence — can a tx between quote and act reduce
  the payout below quote?
- Example: FlashProtocol::flashStake quotes burnFToken return but burnFToken
  doesn't enforce minReturn → front-run reduces yield.

## H. ERC20 non-compliance (boolean return ignored)
- Invariant broken: transfer/transferFrom assumed to revert on failure, but
  some tokens return false.
- Detection signal: plain IERC20 transfer/transferFrom with return value
  ignored; no SafeERC20 / require(bool).
- First check: every token movement — is the boolean captured? Does protocol
  continue as if transferred when it wasn't?
- Example: FlashProtocol::stake transferFrom return ignored → stake recorded
  though tokens never moved.

## I. Governance / voting quorum and takeover
- Invariant broken: quorum effectively zero or proposal/execute in one block.
- Detection signal: minimumVotes/minimumVotesForProposing == 0; no snapshot or
  timelock; treasury swap executable same block as vote.
- Examples: Yapeswap (zero quorum, factory fee repointed), X100Senate (no
  snapshot/timelock, 2/3 seats seized via flash loan + DEX dump).

## J. Bridge / cross-chain validation gaps
- Invariant broken: signatures cover only part of a claim; duplicate-guard keys
  on data including an unsigned tuple.
- Detection signal: `claim` verifies some fields, replay guard ignores unsigned
  proof tuple → same signatures replayed with mutated proofs.
- Examples: Aramid (replay claim, unsigned proof tuple, 16x payout), Allbridge
  CCTP (phantom deposit via unverified attestation), SandboxOFT (delegate
  hijack via approveAndCall).

## K. Proxy / initialization / delegatecall
- Invariant broken: implementation re-initializable; uninitialized proxy
  pointable at attacker code; delegatecall to caller-chosen address.
- Detection signal: initialize without reinitializer guard;
  `_authorizeUpgrade` reachable; self-attestation ("module asks caller if
  enabled").
- Examples: Startale (transient init flag survives constructor → reinit drain),
  FlashLoopAdapter (self-attestation → drain safes), TheRedVillage
  (upgradeTo via forwardRequest).

## L. Randomness / predictable entropy
- Detection signal: block.timestamp / block.blockhash / msg.sender hashed as
  random seed for prize/NFT allocation.
- Example: CosmicSignatureGame (stale deadline lets expired-round bid claim).

Each pattern above is a pre-hunt hypothesis. The hunter opens the target, finds
the code shape, and falsifies with a PoC. Nothing is reported without a PoC
under /tmp/opencode.

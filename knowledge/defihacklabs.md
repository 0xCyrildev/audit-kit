# DeFiHackLabs distilled patterns — SunWeb3Sec/DeFiHackLabs (955 incidents)

Repo layout: `src/test/YYYY-MM/POC_exp.sol` Foundry PoCs, README entries as
`[YYYYMMDD Name - details]`, foundry.toml, add_new_entry.py for intake,
CONTRIBUTING.md for entry format. Chains: mainnet, arbitrum, Base, bsc,
optimism (SHANGHAI_EVM_CHAINS), plus per-PoC RPC endpoints from foundry.toml.

Repeatable root-cause patterns (each = invariant break + detection signal + first check):

## 1. Oracle / price manipulation (most frequent critical class)
- Invariant broken: price read from a spot/AMM source can be moved in the same
  block that a dependent action executes.
- Detection signal: contract reads `slot0`, `getReserves`, `getAmountOut`,
  Chainlink `latestRoundData` without staleness/deviation guard, or Uniswap V3
  TWAP with a window short enough to manipulate in one block.
- First check: is the price used for (a) collateral valuation, (b) liquidation
  threshold, (c) mint/burn ratio, (d) reward calculation — and can a flash loan
  move it before the action settles?
- Examples seen: CAFNY (PancakeSwap v3 slot0 spot, no TWAP/deviation guard,
  flash-loan pump then dump), Meshswap (stale lending oracle), BitCat (reserve
  burn before constant-product check), AmbientCrocSwapDex (native surplus).

## 2. Flash-loan economic / re-entrancy across pools
- Invariant broken: accounting is updated in one pool while the flash-loaned
  asset is moved through another, netting to zero but draining reserves.
- Detection signal: `flashLoan`/callback entry that is permissionless and
  touches two+ pools; `swap`+`sync`/`burn`+`mint` in one tx; `borrow`+`repay`
  in same block; `mint` then `redeem` same tx.
- First check: any function reachable by a fresh contract (no role) that
  calls an external pool then updates internal state based on that pool's
  post-call balance?
- Examples: MAKERDAOFlipKeeper (drain selector no DS_AUTH), TENDRIL (tax side
  effect calls pool controller sellToken then burns reserve), X7Finance
  (claimRevenues adds unaccounted ETH delta), PositionExchange (refund across
  bitmap word boundary).

## 3. Access control missing on privileged entry
- Invariant broken: an owner-only/keeper-only action is reachable by anyone.
- Detection signal: `external`/`public` function that mutates funds/state with
  no `onlyOwner`/`onlyRole`/`nonReentrant` and no msg.sender check.
- First check: every external state-writing function — who can call it? Is the
  check missing entirely, or is it on the wrong address (e.g. tx.origin)?
- Examples: OrderFactory (missing access control on createOrderForBuyer),
  RouterDrain (permissionless swap entry abuses router allowances),
  SquidRouterModule (missing caller check), OpenZeppelinUpgradeable proxy
  initialize reentrancy.

## 4. Reentrancy / checks-effects-interactions violation
- Invariant broken: state updated after external interaction, so a re-entered
  call sees stale state.
- Detection signal: external call (token transfer, pool swap, low-level call)
  before balance/allowance/state update; no `nonReentrant`.
- First check: does any function touch an external contract before writing its
  own accounting? Does a re-entrant call double-credit or over-withdraw?
- Examples: Pool::invest (transfer before _raised update), RootNFTStaking
  (reentrancy in withdraw repeats reward), Joe Agent (reentrancy in
  removeLiquidityViaContract), Orb (refund-before-sell reentrancy).

## 5. ERC20 non-compliance / return value not checked
- Invariant broken: plain `transfer`/`transferFrom` assumed to revert on
  failure, but some tokens return false instead.
- Detection signal: `IERC20(token).transfer(...)` / `.transferFrom(...)` with
  the return value ignored (not `require(...)` or SafeERC20).
- First check: every token movement — is the boolean captured? Does the
  protocol continue as if transferred when it wasn't? (ZRX-style tokens.)
- Examples: FlashProtocol::stake (transferFrom return ignored), Accommodation
  of Non-ERC20-Compliant Tokens.

## 6. Deflationary / fee-on-transfer token accounting mismatch
- Invariant broken: internal bookkeeping uses the transferred `amount`, but the
  token deducts a fee so the pool receives less.
- Detection signal: `safeTransferFrom` followed by internal credit of the full
  `amount` without measuring pre/post balance delta.
- First check: does the pool accept arbitrary ERC20? Is the credited amount
  derived from the call parameter rather than the actual delta?
- Examples: Incompatibility With Deflationary Tokens, FHToken (premature sync).

## 7. Slippage / minimum-return not enforced
- Invariant broken: a quoted return is passed but not asserted on output.
- Detection signal: `quoteX()` called, value forwarded to `burnX()`/`swap()`,
  but no `require(actual >= quoted)` or `minOut` check on the receiving end.
- First check: quote-then-act sequences where the act doesn't re-verify the
  quote (front-run window between quote and execution).
- Examples: FlashProtocol::flashStake (quotedReturn not enforced in burnFToken).

## 8. Insufficient argument validation
- Invariant broken: an address/token assumed to belong to a pair/pool but never
  checked.
- Detection signal: helper reads reserves/weights for `tokenA` after an
  `if (tokenA == token0) ... else` that treats anything != token0 as token1.
- First check: every function taking a token/pool address — is membership
  validated before the value is used in math?
- Examples: FireBirdRouter::getFactoryReserveAndWeights (tokenA not validated).

## 9. Stale data / missing ordering dependency
- Invariant broken: a calculation reads a value that a prior routine should
  have refreshed first.
- Detection signal: function B reads `X` that function A is supposed to update;
  B is called without A first.
- First check: reward/accrual functions that read a "max" or "accumulator"
  updated elsewhere in a different code path.
- Examples: _reCalFs called from dctStake without shareCommission first
  (stale maxEarning).

## 10. Balance/allowance desync across chained contracts
- Invariant broken: two contracts' views of the same balance diverge.
- Detection signal: contract A credits based on its own ledger while contract B
  moves the actual tokens; no reconciliation.
- First check: cross-contract token flows where one side records before the
  other settles.
- Examples: WHALE (transfer-accounting reserve desync), Unifund (cyclic path
  booked as two deltas against same ledger key, no net).

## 11. Rounding / precision drain
- Invariant broken: integer division truncates in the attacker's favour across
  many small operations.
- Detection signal: `* num / den` or `mulDiv` where remainder is dropped, and
  the operation can be repeated (dust accumulation).
- First check: every division in a token/math path — can it be invoked many
  times with small inputs to harvest the truncation?
- Examples: SetProtocol actualizeFee (divceil rounding, zero-fee bump),
  BalancerV1BPool (joinSwapPoolAmountOut rounding drain across 5 pools).

## 12. Signature / replay / nonce issues
- Invariant broken: a signed message is accepted more than once, or the signer
  is self-attested.
- Detection signal: `ecrecover` without nonce/hash recording; signature
  verified by asking the caller "are you enabled?"; deadline unchecked/overflows.
- Examples: Argent (relayed signatures never consumed, deadline overflows),
  FlashLoopAdapter (self-attestation: module asks caller if it's enabled),
  MALT (signature replay).

## 13. Governance / voting takeover
- Invariant broken: voting power can be seized or quorum is effectively zero.
- Detection signal: `minimumVotes`/`minimumVotesForProposing == 0`,
  `applyForSenate` permissionless, no snapshot/timelock on treasury execution.
- Examples: X100Senate (no snapshot/timelock, seize 2/3 seats with flash loan),
  Yapeswap (zero quorum, DAO moves registry), YamFinance (dormant quorum
  governance takeover).

## 14. Bridge / cross-chain validation gaps
- Invariant broken: a cross-chain claim is authenticated on only part of the
  data, or a proof tuple is unsigned.
- Detection signal: `claim` verifies signatures over some fields but the
  duplicate-guard keys on data including an unsigned tuple; `delegateHijack`
  via approveAndCall; `phantom deposit` via unverified message attestation.
- Examples: Aramid (replay claim mutating unsigned proof tuple),
  SandboxOFT (LayerZero delegate hijack), AllbridgeCCTP (phantom deposit),
  Aztec V1 / Aztec Connect (escape hatch proof forgery).

## 15. Proxy / upgrade / initialization issues
- Invariant broken: an implementation can be re-initialized, or an uninitialized
  proxy is pointed at attacker code.
- Detection signal: `initialize` without reinitializer guard; UUP proxy
  `_authorizeUpgrade` reachable; delegatecall to attacker-chosen address.
- Examples: Startale (transient storage init flag outlives constructor),
  EnjinCryptoItems (unprotected registry reinitialization),
  TheRedVillage (forwardRequest relays upgradeTo through _authorizeUpgrade).

## 16. Randomness / predictable entropy
- Invariant broken: on-chain predictable value used as randomness.
- Detection signal: `block.timestamp`, `block.blockhash`, `msg.sender` hashed
  as the random seed for prize/NFT allocation.
- Examples: CosmicSignatureGame (stale deadline), various mint/random
  giveaway contracts.

## 17. NFT / specific logic
- Examples: RootNFTStaking reentrancy, InternetToken (fake callback mints
  INT arbitrarily), NotionalFinance (ERC1155 fCash mint overflow).

Each pattern above is a pre-hunt hypothesis. The hunter opens the target,
finds the code shape, and falsifies with a PoC. Nothing is reported without a
PoC under /tmp/opencode.

# Cairo / Starknet attack vectors

Each entry: what goes wrong, where to look, and what a PoC has to show. Classes that exist on EVM too are listed only where Cairo or Starknet changes how they show up.

## 1. Felt arithmetic

**felt252 wraps silently.** `a - b` on `felt252` never reverts; it wraps modulo the Stark prime P (about 2^251). A balance, points or share counter stored as `felt252` and decremented without an explicit range check lets an attacker go "below zero" and end up with a huge value, which in turn can be moved or converted.

- Look for: `Map<_, felt252>` or `felt252` fields that count value; `-` on felt252; conversions `felt252 -> u256` used in comparisons after the subtraction already happened.
- Prove: start the attacker at 0, perform the subtraction, assert the attacker or a friend now holds value they never had, and if possible convert it into something with real worth (redeem, withdraw).

**Integer types do revert.** `u8..u256` overflow panics in Cairo 1+. Do not report "overflow" on them unless the code uses wrapping helpers (`wrapping_add`, `OverflowingAdd`) or does the maths in felt252 and narrows afterwards.

**Narrowing casts.** `try_into().unwrap()` panics on overflow (a DoS vector if the value is user controlled and the panic blocks others); `into()` from a wider type does not compile. A `felt252 -> u128` with a default on failure (`unwrap_or(0)`) can turn a huge input into 0.

**Division and rounding.** Integer division floors. `amount * fee / 10000` with small amounts rounds to zero; share maths that rounds in the user's favour drains the pool over many calls. felt252 has no `/` operator in Cairo 2 (`7 / 2` on felt252 does not compile). Division on felt252 goes through `core::felt252_div(a, b.try_into().unwrap())`, which is field division (multiplication by the inverse), not integer division: 7 divided by 2 gives a huge number. Field division is legitimate in hashing or curve maths; it is a finding when it computes amounts, shares or prices.

## 2. Access control and ABI exposure

**Helper in the wrong impl.** Every function inside an `#[abi(embed_v0)]` impl, or marked `#[external(v0)]`, is callable by anyone. A "helper" like `credit`, `mint_internal`, `_update` placed in the embedded impl (and in the interface trait) is a public function without an auth check.

- Look for: functions in the interface trait whose names or bodies suggest internal use; a component impl declared `#[embeddable_as(...)]` that holds internal helpers and is embedded with `#[abi(embed_v0)]`.
- Prove: call it from an unprivileged address and assert the state change.

**Missing caller check.** `get_caller_address()` compared against a stored owner/admin. Check every state-changing function. Also check the compared value is the right one (owner vs pending owner, the right role).

**Caller is zero.** For a normal invoke, the protocol calls an account's `__validate__`/`__execute__` with caller address 0. Inside other contracts, `get_caller_address()` is the calling contract or account. Logic that treats `caller == 0` as "admin" or "anyone allowed" is exploitable from an account's `__execute__` only if that account allows it, but tests often hide this.

**Initializers.** Contracts behind a proxy pattern or deployed with an empty constructor use `initialize(...)`. If nothing records that it already ran, anyone can call it again and become owner.

- Prove: honest initialize as owner (`// setup:`), then initialize again from the attacker, assert the owner changed and a privileged function now works for the attacker.

**Upgrades.** `replace_class_syscall(class_hash)` behind a weak or missing check gives full control. Also check that a component's `upgrade` is not reachable via an embedded impl without the owner check.

## 3. Account contracts

**`__execute__` must only be called by the protocol.** OpenZeppelin's account asserts `get_caller_address().is_zero()`. Without it, any contract can call `__execute__` on the account and run arbitrary calls as the account, skipping `__validate__` and the signature. Typical impact: call `set_public_key` on itself and take the account over, or move its tokens.

- Prove: from an attacker address call `__execute__` with a `Call` to the account's own `set_public_key` (or to a token `transfer`), assert the effect. Note: when the account calls itself, its `get_caller_address()` is the account, so `only self` checks pass. Use `cheat_caller_address(.., CheatSpan::TargetCalls(1))`, not `start_cheat_caller_address`, or the inner self-call will also see the attacker as caller and the test will fail for the wrong reason.

**`__validate__` side effects or unbounded work.** Validation should be cheap and side-effect free; a `__validate__` that writes storage or calls other contracts can be abused or can break under the sequencer's validation limits.

**Signature length and shape.** `is_valid_signature` that indexes `signature[0], signature[1]` without checking the length, or that accepts extra elements, or that returns something other than `VALIDATED`/`'VALID'` on success, breaks integrators.

## 4. Signatures and replay

**No nonce.** Off-chain signed actions (permits, meta-transactions, signed transfers, claims) need a per-signer nonce that is part of the hash and is consumed. Without it the same signature works again.

**Missing domain.** The hash must bind the chain id (`get_tx_info().chain_id`) and the verifying contract (`get_contract_address()`), ideally via SNIP-12 typed data. Without the chain id a mainnet signature replays on testnet forks or the other way round; without the contract address a signature for one deployment works on another.

**Malleability is rarely the issue.** `(r, s)` and `(r, N - s)` both verify on the Stark curve, but that only matters when the contract tracks used signatures by their bytes (a `Map<(r, s), bool>` "already used" set) instead of by nonce or by message hash. Without that, it is not a finding. Focus on replay and on what the hash leaves out (amount, recipient, deadline).

- Prove: sign with `KeyPairTrait` in the test, submit once honestly, then submit the same `(r, s)` again from the attacker and assert the second effect.

## 5. L1 <-> L2 messaging

**`#[l1_handler]` must check `from_address`.** The first argument of an L1 handler is the L1 sender. Anyone on Ethereum can send a message to any L2 contract and selector. A handler that mints, credits or changes config without `assert(from_address == expected_l1_contract)` lets anyone mint.

- Prove: `L1HandlerTrait::new(contract, selector!("handler")).execute(rogue_l1_address, payload)` and assert the mint.

**L1 address range.** An Ethereum address is 160 bits; a felt252 is about 251. Withdrawals that send a felt252 `l1_recipient` to L1 without converting through `EthAddress` (which checks the range) can burn L2 funds for a recipient the L1 contract can never pay. Same for zero.

- Prove: withdraw to `2**160`, assert the L2 balance is burned and the L2->L1 message carries the unrepresentable value (`spy_messages_to_l1`).

**Payload layout.** u256 travels as two felts (low, high). A handler that reads one felt for an amount, or an L2->L1 payload that the L1 side decodes in a different order, loses or inflates value. Compare both sides if the L1 contract is in scope.

**Message cancellation and failures.** L1->L2 messages that fail on L2 can be cancelled on L1 after a delay. If the L2 handler can revert for user-controlled reasons, deposits get stuck until cancellation. Check the handler for panics an attacker can trigger (for example a recipient that cannot receive).

## 6. Reentrancy and external calls

Cairo has no fallback functions, but any call to an attacker-supplied contract (receiver hooks, `on_*` callbacks, token hooks, flash-loan callbacks, arbitrary `Dispatcher` targets) hands over control. If state that guards the action (allocation, balance, a claimed flag) is updated after the external call, the callee can call back in.

- Look for: dispatcher calls whose `contract_address` comes from storage the user sets or from calldata, followed by storage writes.
- Prove: deploy an attacker contract inside the test file (a `#[starknet::contract]` module in the test is fine), register it as the receiver, re-enter, assert the total taken exceeds the allocation. When admin setup uses `start_cheat_caller_address`, call `stop_cheat_caller_address` before the attack or every call into the target (including the re-entrant one) will appear to come from the admin.

**Arbitrary call targets.** Functions that take a contract address and selector from calldata and call them (routers, multicall, executors) can be pointed at tokens the contract holds approvals or balances for.

**`library_call_syscall` with user class hash.** Runs foreign code in this contract's storage context: equivalent to delegatecall to an attacker contract.

## 7. Storage

**Storage collisions in components.** `#[substorage(v0)]` places a component's storage variables in the contract's own flat namespace (address = `sn_keccak(name)`), so a component and the contract, or two components, that declare a variable with the same name share one slot. `#[flat]` on a storage node removes its path prefix and has the same effect. Look for same-named storage variables across embedded components, `#[flat]` nodes, and manual `storage_base_address` arithmetic.

**Map key mistakes.** A `Map<(A, B), V>` read with the tuple in the wrong order, or a key that does not include the user (global instead of per-user), lets one user consume another's state.

**Uninitialised reads.** Storage reads return zero for unset keys. Logic that treats zero as a valid value (zero address as "no restriction", zero timestamp as "never") can be fooled.

## 8. Tokens and value flow

**ERC20 return values.** Starknet ERC20s return `bool` on `transfer`/`transfer_from`; most revert on failure, but some return false. Code that ignores the bool can account for tokens it never received when the token is out of scope.

**camelCase vs snake_case.** Older Starknet tokens expose `transferFrom`/`balanceOf`; newer ones `transfer_from`/`balance_of`. A contract that calls only one form will fail (DoS) or, with a fallback dispatcher, may call the wrong function. Usually Low unless funds get stuck.

**Fee-on-transfer and rebasing tokens.** Same accounting issues as EVM: credit the amount actually received, not the amount requested.

## 9. Time, block data and sequencer

**Timestamps.** `get_block_timestamp()` is set by the sequencer; small drift is possible. Treat sub-minute precision as unreliable.

**Sequencer ordering.** Starknet currently has a centralised sequencer with FCFS-like ordering, so classic mempool front-running is limited, but do not assume it is impossible; report MEV-dependent issues with that caveat.

**Block number vs timestamp.** Reward maths that mixes the two, or uses block numbers to measure time, drifts with block time changes.

## 10. Denial of service

**Unbounded loops** over user-growable arrays or storage vecs run out of gas (Starknet steps / L2 gas) and brick the function for everyone.

**Panics in shared paths.** A user-controlled `unwrap()`, `expect()` or assert in a function others depend on (a settle, a distribute) lets one user block everyone.

**Deploy address squatting.** `deploy_syscall` with a predictable salt and `deploy_from_zero = false` gives an address that someone else can pre-empt only if they control the deployer; with `deploy_from_zero = true`, anyone can deploy the same class with the same salt and calldata to that address first.

## 11. Upgrade safety (informational unless exploitable)

Storage layout changes across `replace_class`, removed functions still referenced by other contracts, and events with changed keys break integrators and indexers. Report only with a concrete broken flow.

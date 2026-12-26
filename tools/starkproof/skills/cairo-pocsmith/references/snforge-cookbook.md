# snforge cookbook for attacker PoCs

Every snippet here was compiled and run with Scarb 2.22 / snforge 0.64.1 (`snforge_std = "0.64.1"`). For older versions, check the names in your `snforge_std` source (`find ~/.cache/scarb -path "*snforge_std*" -name "*.cairo"`).

`Scarb.toml` needs:

```toml
[dev-dependencies]
snforge_std = "0.64.1"
assert_macros = "2.22.0"

[[target.starknet-contract]]
sierra = true

[tool.scarb]
allow-prebuilt-plugins = ["snforge_std"]
```

Tests in `tests/` are an integration crate: import the package by its name (`use my_package::{IFooDispatcher, IFooDispatcherTrait};`).

## Deploy

```cairo
use snforge_std::{ContractClassTrait, DeclareResultTrait, declare};

let class = declare("MyContract").unwrap().contract_class();
let (addr, _) = class.deploy(@array![arg1, arg2.into()]).unwrap();
let c = IMyContractDispatcher { contract_address: addr };
```

Constructor arguments are serialised felts: a `u256` is two felts (low, high), a `ContractAddress` is `addr.into()`, a `ByteArray` needs `Serde::serialize`.

## Act as someone

```cairo
use snforge_std::{start_cheat_caller_address, stop_cheat_caller_address};

start_cheat_caller_address(addr, owner);     // every call INTO addr sees owner as caller
c.setup_call();
stop_cheat_caller_address(addr);

start_cheat_caller_address(addr, attacker);
c.attack();
```

One call only (needed when the target calls itself and the inner call must see the real caller):

```cairo
use snforge_std::{CheatSpan, cheat_caller_address};

cheat_caller_address(addr, attacker, CheatSpan::TargetCalls(1));
```

Addresses: `let attacker: ContractAddress = 0xbad.try_into().unwrap();`

## Call a function that is not in the interface

When you suspect a function is exposed but it is not in the published trait, declare a local interface with the selector you want and call through its dispatcher. If the entrypoint does not exist, the call fails with `ENTRYPOINT_NOT_FOUND`, which is how you refute it.

```cairo
#[starknet::interface]
trait IRaw<T> { fn credit(ref self: T, account: ContractAddress, amount: u128); }

IRawDispatcher { contract_address: addr }.credit(attacker, 1000);
```

## L1 handler

```cairo
use snforge_std::L1HandlerTrait;

let h = L1HandlerTrait::new(addr, selector!("handle_deposit"));
h.execute(from_l1_address, array![recipient.into(), amount_low, amount_high].span()).unwrap();
```

The payload is everything after `from_address`, serialised. `execute` returns a `Result`; `unwrap()` it so a revert fails the test.

## L2 -> L1 messages

```cairo
use snforge_std::{spy_messages_to_l1, MessageToL1SpyAssertionsTrait, MessageToL1};

let mut spy = spy_messages_to_l1();
c.withdraw(500, bad_recipient);
spy.assert_sent(@array![(addr, MessageToL1 {
    to_address: l1_bridge.try_into().unwrap(),
    payload: array![bad_recipient, 500, 0],
})]);
```

## Signatures (Stark curve)

```cairo
use snforge_std::signature::KeyPairTrait;
use snforge_std::signature::stark_curve::{StarkCurveKeyPairImpl, StarkCurveSignerImpl};

let kp = KeyPairTrait::<felt252, felt252>::from_secret_key(0x1234567);
let (r, s) = kp.sign(message_hash).unwrap();
```

Get `message_hash` from the contract's own hash function when it has one, so the test signs exactly what the contract checks.

## Attacker contracts

Define them in the test file. They can import the package's dispatchers and implement its callback traits:

```cairo
#[starknet::contract]
mod Reenter {
    use my_package::{ITargetDispatcher, ITargetDispatcherTrait, IReceiver};
    use starknet::storage::{StoragePointerReadAccess, StoragePointerWriteAccess};

    #[storage]
    struct Storage { target: starknet::ContractAddress, depth: u8 }

    #[constructor]
    fn constructor(ref self: ContractState, target: starknet::ContractAddress) {
        self.target.write(target);
    }

    #[abi(embed_v0)]
    impl R of IReceiver<ContractState> {
        fn on_claim(ref self: ContractState, amount: u128) {
            if self.depth.read() < 4 {
                self.depth.write(self.depth.read() + 1);
                ITargetDispatcher { contract_address: self.target.read() }.claim();
            }
        }
    }
}
```

Then `declare("Reenter")` works like any package contract.

## Time and block

```cairo
use snforge_std::{start_cheat_block_timestamp_global, start_cheat_block_number_global};
start_cheat_block_timestamp_global(1_700_000_000);
```

## Expect a revert (for REFUTED evidence)

```cairo
#[test]
#[should_panic(expected: 'only owner')]
fn refute_h3_owner_guard() { ... }
```

Use this only to document a refutation. A CONFIRMED PoC must never use `should_panic`.

## Run

```bash
snforge test poc_h3            # filter by name substring
snforge test poc_h3 --exact    # needs the full path: <crate>_integrationtest::pocsmith::poc_h3::...
```

## Pitfalls that produce wrong verdicts

- **Caller cheat leaks into nested calls.** `start_cheat_caller_address(addr, X)` affects every call into `addr` until stopped, including calls the contract makes to itself and re-entrant calls from your attacker contract. Self-calls then see X instead of `addr`, and "only self" checks fail: a false refute. Use `CheatSpan::TargetCalls(1)` or stop the cheat.
- **Admin cheat left on during the attack.** Setup as owner, forget `stop_cheat_caller_address`, and the attack "works" because it ran as owner: a false confirm. Always stop or overwrite before the attack, and assert the attacker is not privileged.
- **Unwrapping the L1 handler result.** Without `.unwrap()`, a reverted handler returns `Err` silently and later asserts may pass on stale state.
- **felt252 literals.** Large values such as `2**160` must be written in hex (`0x10000000000000000000000000000000000000000`); there is no `**` operator.
- **u256 in calldata.** Two felts, low first. Passing one felt shifts every later argument.
- **Shared `target/` dir.** Two `snforge test` runs in the same package at once corrupt each other's build. Run sequentially.
- **Integration crate name.** Test paths are `<package>_integrationtest::<module>::<test>`. A filter that matches nothing reports `0 passed, 0 failed`, which is not a PASS.

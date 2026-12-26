// pocsmith PoC template. Copy to tests/pocsmith/poc_<id>.cairo and register it
// with `pub mod poc_<id>;` in tests/pocsmith.cairo.
//
// Rules: do not touch src/. Privileged steps are marked `// setup:` and happen
// before the attack. The final asserts must show impact, not just "no revert".

use snforge_std::{
    ContractClassTrait, DeclareResultTrait, declare, start_cheat_caller_address,
    stop_cheat_caller_address,
};
use starknet::ContractAddress;
// use <package>::{ITargetDispatcher, ITargetDispatcherTrait};

fn addr(v: felt252) -> ContractAddress {
    v.try_into().unwrap()
}

#[test]
fn poc_hX_short_slug() {
    let owner = addr(0x0123);
    let attacker = addr(0xbad);

    // setup: deploy and put the protocol into a normal, honest state
    let (target, _) = declare("Target").unwrap().contract_class().deploy(@array![owner.into()]).unwrap();
    // let t = ITargetDispatcher { contract_address: target };
    start_cheat_caller_address(target, owner);
    // t.honest_setup(...);
    stop_cheat_caller_address(target);

    // record the "before" numbers the impact assert compares against
    // let before = t.balance_of(attacker);

    // attack: only the attacker from here on
    start_cheat_caller_address(target, attacker);
    // t.exploit(...);
    stop_cheat_caller_address(target);

    // impact: something an attacker should not be able to cause
    // assert(t.balance_of(attacker) > before, 'no profit');
}

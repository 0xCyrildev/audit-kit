use app::{IBridgedTokenDispatcher, IBridgedTokenDispatcherTrait};
use snforge_std::{
    ContractClassTrait, DeclareResultTrait, L1HandlerTrait, declare, spy_messages_to_l1,
    start_cheat_caller_address, MessageToL1SpyAssertionsTrait, MessageToL1,
};
use starknet::ContractAddress;

#[test]
fn poc_withdraw_to_unrepresentable_l1_address() {
    let bridge: felt252 = 0x1111;
    let (addr, _) = declare("BridgedToken").unwrap().contract_class().deploy(@array![bridge]).unwrap();
    let token = IBridgedTokenDispatcher { contract_address: addr };
    let user: ContractAddress = 0xabc.try_into().unwrap();
    L1HandlerTrait::new(addr, selector!("handle_deposit")).execute(bridge, array![user.into(), 500, 0].span()).unwrap();
    // 2**160: not a valid Ethereum address, the L1 side can never pay it out
    let bad_recipient: felt252 = 0x10000000000000000000000000000000000000000;
    let mut spy = spy_messages_to_l1();
    start_cheat_caller_address(addr, user);
    token.withdraw(500, bad_recipient);
    assert(token.balance_of(user) == 0, 'not burned');
    spy.assert_sent(@array![(addr, MessageToL1 { to_address: bridge.try_into().unwrap(), payload: array![bad_recipient, 500, 0] })]);
}

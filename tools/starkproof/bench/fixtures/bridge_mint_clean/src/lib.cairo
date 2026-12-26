use starknet::ContractAddress;

#[starknet::interface]
pub trait IBridgedToken<TState> {
    fn balance_of(self: @TState, account: ContractAddress) -> u256;
    fn total_supply(self: @TState) -> u256;
    fn l1_bridge(self: @TState) -> felt252;
    fn withdraw(ref self: TState, amount: u256, l1_recipient: felt252);
}

#[starknet::contract]
pub mod BridgedToken {
    use core::num::traits::Zero;
    use starknet::storage::{
        Map, StorageMapReadAccess, StorageMapWriteAccess, StoragePointerReadAccess,
        StoragePointerWriteAccess,
    };
    use starknet::syscalls::send_message_to_l1_syscall;
    use starknet::{ContractAddress, EthAddress, SyscallResultTrait, get_caller_address};

    #[storage]
    struct Storage {
        balances: Map<ContractAddress, u256>,
        supply: u256,
        l1_bridge: felt252,
    }

    #[event]
    #[derive(Drop, starknet::Event)]
    pub enum Event {
        Deposited: Deposited,
        Withdrawn: Withdrawn,
    }

    #[derive(Drop, starknet::Event)]
    pub struct Deposited {
        #[key]
        pub recipient: ContractAddress,
        pub amount: u256,
    }

    #[derive(Drop, starknet::Event)]
    pub struct Withdrawn {
        #[key]
        pub account: ContractAddress,
        pub l1_recipient: felt252,
        pub amount: u256,
    }

    #[constructor]
    fn constructor(ref self: ContractState, l1_bridge: felt252) {
        assert(l1_bridge != 0, 'bridge is zero');
        self.l1_bridge.write(l1_bridge);
    }

    #[l1_handler]
    fn handle_deposit(
        ref self: ContractState, from_address: felt252, recipient: ContractAddress, amount: u256,
    ) {
        assert(from_address == self.l1_bridge.read(), 'unknown l1 sender');
        assert(recipient.is_non_zero(), 'recipient is zero');
        self.balances.write(recipient, self.balances.read(recipient) + amount);
        self.supply.write(self.supply.read() + amount);
        self.emit(Deposited { recipient, amount });
    }

    #[abi(embed_v0)]
    impl BridgedTokenImpl of super::IBridgedToken<ContractState> {
        fn balance_of(self: @ContractState, account: ContractAddress) -> u256 {
            self.balances.read(account)
        }

        fn total_supply(self: @ContractState) -> u256 {
            self.supply.read()
        }

        fn l1_bridge(self: @ContractState) -> felt252 {
            self.l1_bridge.read()
        }

        fn withdraw(ref self: ContractState, amount: u256, l1_recipient: felt252) {
            let recipient: EthAddress = l1_recipient.try_into().expect('invalid l1 recipient');
            assert(recipient.is_non_zero(), 'l1 recipient is zero');
            let caller = get_caller_address();
            let balance = self.balances.read(caller);
            assert(balance >= amount, 'insufficient balance');
            self.balances.write(caller, balance - amount);
            self.supply.write(self.supply.read() - amount);
            let payload = array![l1_recipient, amount.low.into(), amount.high.into()];
            send_message_to_l1_syscall(self.l1_bridge.read(), payload.span()).unwrap_syscall();
            self.emit(Withdrawn { account: caller, l1_recipient, amount });
        }
    }
}

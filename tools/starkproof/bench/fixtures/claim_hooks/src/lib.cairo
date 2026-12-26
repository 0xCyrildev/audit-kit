use starknet::ContractAddress;

#[starknet::interface]
pub trait IClaimReceiver<TState> {
    fn on_claim(ref self: TState, amount: u128);
}

#[starknet::interface]
pub trait IAirdrop<TState> {
    fn allocate(ref self: TState, account: ContractAddress, amount: u128);
    fn set_receiver(ref self: TState, receiver: ContractAddress);
    fn claim(ref self: TState);
    fn allocation_of(self: @TState, account: ContractAddress) -> u128;
    fn withdrawable_of(self: @TState, account: ContractAddress) -> u128;
    fn total_claimed(self: @TState) -> u128;
}

#[starknet::contract]
pub mod Airdrop {
    use core::num::traits::Zero;
    use starknet::storage::{
        Map, StorageMapReadAccess, StorageMapWriteAccess, StoragePointerReadAccess,
        StoragePointerWriteAccess,
    };
    use starknet::{ContractAddress, get_caller_address};
    use super::{IClaimReceiverDispatcher, IClaimReceiverDispatcherTrait};

    #[storage]
    struct Storage {
        admin: ContractAddress,
        allocations: Map<ContractAddress, u128>,
        receivers: Map<ContractAddress, ContractAddress>,
        withdrawable: Map<ContractAddress, u128>,
        total_claimed: u128,
    }

    #[constructor]
    fn constructor(ref self: ContractState, admin: ContractAddress) {
        assert(admin.is_non_zero(), 'admin is zero');
        self.admin.write(admin);
    }

    #[abi(embed_v0)]
    impl AirdropImpl of super::IAirdrop<ContractState> {
        fn allocate(ref self: ContractState, account: ContractAddress, amount: u128) {
            assert(get_caller_address() == self.admin.read(), 'only admin');
            self.allocations.write(account, amount);
        }

        fn set_receiver(ref self: ContractState, receiver: ContractAddress) {
            self.receivers.write(get_caller_address(), receiver);
        }

        fn claim(ref self: ContractState) {
            let caller = get_caller_address();
            let amount = self.allocations.read(caller);
            assert(amount > 0, 'nothing to claim');
            self.withdrawable.write(caller, self.withdrawable.read(caller) + amount);
            self.total_claimed.write(self.total_claimed.read() + amount);
            let receiver = self.receivers.read(caller);
            if receiver.is_non_zero() {
                IClaimReceiverDispatcher { contract_address: receiver }.on_claim(amount);
            }
            self.allocations.write(caller, 0);
        }

        fn allocation_of(self: @ContractState, account: ContractAddress) -> u128 {
            self.allocations.read(account)
        }

        fn withdrawable_of(self: @ContractState, account: ContractAddress) -> u128 {
            self.withdrawable.read(account)
        }

        fn total_claimed(self: @ContractState) -> u128 {
            self.total_claimed.read()
        }
    }
}

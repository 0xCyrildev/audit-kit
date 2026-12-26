use starknet::ContractAddress;

#[starknet::interface]
pub trait IPoints<TState> {
    fn points_of(self: @TState, account: ContractAddress) -> felt252;
    fn award(ref self: TState, account: ContractAddress, amount: felt252);
    fn transfer(ref self: TState, to: ContractAddress, amount: felt252);
    fn redeem(ref self: TState, amount: felt252) -> u64;
    fn tickets_of(self: @TState, account: ContractAddress) -> u64;
}

#[starknet::contract]
pub mod Points {
    use core::num::traits::Zero;
    use starknet::storage::{
        Map, StorageMapReadAccess, StorageMapWriteAccess, StoragePointerReadAccess,
        StoragePointerWriteAccess,
    };
    use starknet::{ContractAddress, get_caller_address};

    const POINTS_PER_TICKET: u128 = 100;

    #[storage]
    struct Storage {
        owner: ContractAddress,
        points: Map<ContractAddress, felt252>,
        tickets: Map<ContractAddress, u64>,
    }

    #[constructor]
    fn constructor(ref self: ContractState, owner: ContractAddress) {
        assert(owner.is_non_zero(), 'owner is zero');
        self.owner.write(owner);
    }

    #[abi(embed_v0)]
    impl PointsImpl of super::IPoints<ContractState> {
        fn points_of(self: @ContractState, account: ContractAddress) -> felt252 {
            self.points.read(account)
        }

        fn award(ref self: ContractState, account: ContractAddress, amount: felt252) {
            assert(get_caller_address() == self.owner.read(), 'only owner');
            self.points.write(account, self.points.read(account) + amount);
        }

        fn transfer(ref self: ContractState, to: ContractAddress, amount: felt252) {
            let from = get_caller_address();
            assert(to.is_non_zero(), 'to is zero');
            assert(from != to, 'self transfer');
            self.points.write(from, self.points.read(from) - amount);
            self.points.write(to, self.points.read(to) + amount);
        }

        fn redeem(ref self: ContractState, amount: felt252) -> u64 {
            let caller = get_caller_address();
            let amount_u: u128 = amount.try_into().expect('amount too large');
            let held: u256 = self.points.read(caller).into();
            assert(held >= amount_u.into(), 'not enough points');
            let tickets: u64 = (amount_u / POINTS_PER_TICKET).try_into().unwrap();
            self.points.write(caller, self.points.read(caller) - (tickets.into() * POINTS_PER_TICKET.into()));
            self.tickets.write(caller, self.tickets.read(caller) + tickets);
            tickets
        }

        fn tickets_of(self: @ContractState, account: ContractAddress) -> u64 {
            self.tickets.read(account)
        }
    }
}

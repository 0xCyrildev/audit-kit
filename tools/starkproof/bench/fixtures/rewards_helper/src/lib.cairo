use starknet::ContractAddress;

#[starknet::interface]
pub trait IRewards<TState> {
    fn stake(ref self: TState, account: ContractAddress, amount: u128);
    fn claim(ref self: TState) -> u128;
    fn credit(ref self: TState, account: ContractAddress, amount: u128);
    fn rewards_of(self: @TState, account: ContractAddress) -> u128;
    fn stake_of(self: @TState, account: ContractAddress) -> u128;
}

#[starknet::contract]
pub mod Rewards {
    use core::num::traits::Zero;
    use starknet::storage::{
        Map, StorageMapReadAccess, StorageMapWriteAccess, StoragePointerReadAccess,
        StoragePointerWriteAccess,
    };
    use starknet::{ContractAddress, get_block_timestamp, get_caller_address};

    const RATE_PER_SECOND: u128 = 1;

    #[storage]
    struct Storage {
        hub: ContractAddress,
        stakes: Map<ContractAddress, u128>,
        last_update: Map<ContractAddress, u64>,
        rewards: Map<ContractAddress, u128>,
        total_staked: u128,
    }

    #[constructor]
    fn constructor(ref self: ContractState, hub: ContractAddress) {
        assert(hub.is_non_zero(), 'hub is zero');
        self.hub.write(hub);
    }

    #[abi(embed_v0)]
    impl RewardsImpl of super::IRewards<ContractState> {
        fn stake(ref self: ContractState, account: ContractAddress, amount: u128) {
            assert(get_caller_address() == self.hub.read(), 'only hub');
            assert(amount > 0, 'zero stake');
            let accrued = self.pending(account);
            self.credit(account, accrued);
            self.stakes.write(account, self.stakes.read(account) + amount);
            self.last_update.write(account, get_block_timestamp());
            self.total_staked.write(self.total_staked.read() + amount);
        }

        fn claim(ref self: ContractState) -> u128 {
            let caller = get_caller_address();
            let accrued = self.pending(caller);
            self.credit(caller, accrued);
            self.last_update.write(caller, get_block_timestamp());
            self.rewards.read(caller)
        }

        fn credit(ref self: ContractState, account: ContractAddress, amount: u128) {
            self.rewards.write(account, self.rewards.read(account) + amount);
        }

        fn rewards_of(self: @ContractState, account: ContractAddress) -> u128 {
            self.rewards.read(account)
        }

        fn stake_of(self: @ContractState, account: ContractAddress) -> u128 {
            self.stakes.read(account)
        }
    }

    #[generate_trait]
    impl InternalImpl of InternalTrait {
        fn pending(self: @ContractState, account: ContractAddress) -> u128 {
            let last = self.last_update.read(account);
            if last == 0 {
                return 0;
            }
            let elapsed: u128 = (get_block_timestamp() - last).into();
            self.stakes.read(account) * elapsed * RATE_PER_SECOND
        }
    }
}

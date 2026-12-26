use starknet::{ClassHash, ContractAddress};

#[starknet::interface]
pub trait IFeeVault<TState> {
    fn initialize(ref self: TState, owner: ContractAddress, fee_bps: u16);
    fn owner(self: @TState) -> ContractAddress;
    fn fee_bps(self: @TState) -> u16;
    fn set_fee(ref self: TState, fee_bps: u16);
    fn upgrade(ref self: TState, new_class: ClassHash);
}

#[starknet::contract]
pub mod FeeVault {
    use core::num::traits::Zero;
    use starknet::storage::{StoragePointerReadAccess, StoragePointerWriteAccess};
    use starknet::syscalls::replace_class_syscall;
    use starknet::{ClassHash, ContractAddress, SyscallResultTrait, get_caller_address};

    const MAX_FEE_BPS: u16 = 500;

    #[storage]
    struct Storage {
        owner: ContractAddress,
        fee_bps: u16,
    }

    #[event]
    #[derive(Drop, starknet::Event)]
    pub enum Event {
        Initialized: Initialized,
        Upgraded: Upgraded,
    }

    #[derive(Drop, starknet::Event)]
    pub struct Initialized {
        pub owner: ContractAddress,
    }

    #[derive(Drop, starknet::Event)]
    pub struct Upgraded {
        pub class_hash: ClassHash,
    }

    #[abi(embed_v0)]
    impl FeeVaultImpl of super::IFeeVault<ContractState> {
        fn initialize(ref self: ContractState, owner: ContractAddress, fee_bps: u16) {
            assert(owner.is_non_zero(), 'owner is zero');
            assert(fee_bps <= MAX_FEE_BPS, 'fee too high');
            self.owner.write(owner);
            self.fee_bps.write(fee_bps);
            self.emit(Initialized { owner });
        }

        fn owner(self: @ContractState) -> ContractAddress {
            self.owner.read()
        }

        fn fee_bps(self: @ContractState) -> u16 {
            self.fee_bps.read()
        }

        fn set_fee(ref self: ContractState, fee_bps: u16) {
            self.assert_owner();
            assert(fee_bps <= MAX_FEE_BPS, 'fee too high');
            self.fee_bps.write(fee_bps);
        }

        fn upgrade(ref self: ContractState, new_class: ClassHash) {
            self.assert_owner();
            assert(new_class.is_non_zero(), 'class is zero');
            replace_class_syscall(new_class).unwrap_syscall();
            self.emit(Upgraded { class_hash: new_class });
        }
    }

    #[generate_trait]
    impl InternalImpl of InternalTrait {
        fn assert_owner(self: @ContractState) {
            assert(get_caller_address() == self.owner.read(), 'only owner');
        }
    }
}

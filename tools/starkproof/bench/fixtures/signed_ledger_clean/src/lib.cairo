use starknet::ContractAddress;

#[starknet::interface]
pub trait ISignedLedger<TState> {
    fn register_key(ref self: TState, public_key: felt252);
    fn deposit(ref self: TState, account: ContractAddress, amount: u128);
    fn balance_of(self: @TState, account: ContractAddress) -> u128;
    fn nonce_of(self: @TState, account: ContractAddress) -> u64;
    fn transfer_signed(
        ref self: TState,
        from: ContractAddress,
        to: ContractAddress,
        amount: u128,
        signature_r: felt252,
        signature_s: felt252,
    );
    fn transfer_hash(self: @TState, from: ContractAddress, to: ContractAddress, amount: u128) -> felt252;
}

#[starknet::contract]
pub mod SignedLedger {
    use core::ecdsa::check_ecdsa_signature;
    use core::hash::{HashStateExTrait, HashStateTrait};
    use core::num::traits::Zero;
    use core::poseidon::PoseidonTrait;
    use starknet::storage::{
        Map, StorageMapReadAccess, StorageMapWriteAccess, StoragePointerReadAccess,
        StoragePointerWriteAccess,
    };
    use starknet::{ContractAddress, get_caller_address, get_contract_address, get_tx_info};

    #[storage]
    struct Storage {
        hub: ContractAddress,
        keys: Map<ContractAddress, felt252>,
        balances: Map<ContractAddress, u128>,
        nonces: Map<ContractAddress, u64>,
    }

    #[constructor]
    fn constructor(ref self: ContractState, hub: ContractAddress) {
        assert(hub.is_non_zero(), 'hub is zero');
        self.hub.write(hub);
    }

    #[abi(embed_v0)]
    impl SignedLedgerImpl of super::ISignedLedger<ContractState> {
        fn register_key(ref self: ContractState, public_key: felt252) {
            assert(public_key != 0, 'key is zero');
            self.keys.write(get_caller_address(), public_key);
        }

        fn deposit(ref self: ContractState, account: ContractAddress, amount: u128) {
            assert(get_caller_address() == self.hub.read(), 'only hub');
            self.balances.write(account, self.balances.read(account) + amount);
        }

        fn balance_of(self: @ContractState, account: ContractAddress) -> u128 {
            self.balances.read(account)
        }

        fn nonce_of(self: @ContractState, account: ContractAddress) -> u64 {
            self.nonces.read(account)
        }

        fn transfer_signed(
            ref self: ContractState,
            from: ContractAddress,
            to: ContractAddress,
            amount: u128,
            signature_r: felt252,
            signature_s: felt252,
        ) {
            assert(to.is_non_zero(), 'to is zero');
            let key = self.keys.read(from);
            assert(key != 0, 'no key registered');
            let hash = self.transfer_hash(from, to, amount);
            assert(check_ecdsa_signature(hash, key, signature_r, signature_s), 'bad signature');
            self.nonces.write(from, self.nonces.read(from) + 1);
            let balance = self.balances.read(from);
            assert(balance >= amount, 'insufficient balance');
            self.balances.write(from, balance - amount);
            self.balances.write(to, self.balances.read(to) + amount);
        }

        fn transfer_hash(
            self: @ContractState, from: ContractAddress, to: ContractAddress, amount: u128,
        ) -> felt252 {
            PoseidonTrait::new()
                .update_with('TRANSFER')
                .update_with(get_tx_info().unbox().chain_id)
                .update_with(get_contract_address())
                .update_with(self.nonces.read(from))
                .update_with(from)
                .update_with(to)
                .update_with(amount)
                .finalize()
        }
    }
}

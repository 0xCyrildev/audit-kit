use starknet::account::Call;

#[starknet::interface]
pub trait IAccount<TState> {
    fn __validate__(self: @TState, calls: Array<Call>) -> felt252;
    fn __execute__(ref self: TState, calls: Array<Call>) -> Array<Span<felt252>>;
    fn is_valid_signature(self: @TState, hash: felt252, signature: Array<felt252>) -> felt252;
    fn get_public_key(self: @TState) -> felt252;
    fn set_public_key(ref self: TState, new_key: felt252);
}

#[starknet::contract(account)]
pub mod SimpleAccount {
    use core::ecdsa::check_ecdsa_signature;
    use core::num::traits::Zero;
    use starknet::account::Call;
    use starknet::storage::{StoragePointerReadAccess, StoragePointerWriteAccess};
    use starknet::syscalls::call_contract_syscall;
    use starknet::{SyscallResultTrait, VALIDATED, get_caller_address, get_contract_address, get_tx_info};

    #[storage]
    struct Storage {
        public_key: felt252,
    }

    #[constructor]
    fn constructor(ref self: ContractState, public_key: felt252) {
        assert(public_key != 0, 'key is zero');
        self.public_key.write(public_key);
    }

    #[abi(embed_v0)]
    impl AccountImpl of super::IAccount<ContractState> {
        fn __validate__(self: @ContractState, calls: Array<Call>) -> felt252 {
            let tx = get_tx_info().unbox();
            assert(self.check(tx.transaction_hash, tx.signature), 'invalid signature');
            VALIDATED
        }

        fn __execute__(ref self: ContractState, calls: Array<Call>) -> Array<Span<felt252>> {
            assert(get_caller_address().is_zero(), 'invalid caller');
            let mut results = array![];
            for call in calls.span() {
                let res = call_contract_syscall(*call.to, *call.selector, *call.calldata)
                    .unwrap_syscall();
                results.append(res);
            }
            results
        }

        fn is_valid_signature(
            self: @ContractState, hash: felt252, signature: Array<felt252>,
        ) -> felt252 {
            if self.check(hash, signature.span()) {
                VALIDATED
            } else {
                0
            }
        }

        fn get_public_key(self: @ContractState) -> felt252 {
            self.public_key.read()
        }

        fn set_public_key(ref self: ContractState, new_key: felt252) {
            assert(get_caller_address() == get_contract_address(), 'only self');
            assert(new_key != 0, 'key is zero');
            self.public_key.write(new_key);
        }
    }

    #[generate_trait]
    impl InternalImpl of InternalTrait {
        fn check(self: @ContractState, hash: felt252, signature: Span<felt252>) -> bool {
            if signature.len() != 2 {
                return false;
            }
            check_ecdsa_signature(hash, self.public_key.read(), *signature.at(0), *signature.at(1))
        }
    }
}

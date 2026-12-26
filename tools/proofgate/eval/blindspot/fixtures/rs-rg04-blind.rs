use litesvm::LiteSVM;
use solana_sdk::account::Account;
use solana_sdk::instruction::Instruction;
use solana_sdk::pubkey::Pubkey;
use solana_sdk::signature::{Keypair, Signer};
use solana_sdk::transaction::Transaction;

fn send(svm: &mut LiteSVM, ix: Instruction, signers: &[&Keypair]) {
    let payer = signers[0].pubkey();
    let tx = Transaction::new_signed_with_payer(&[ix], Some(&payer), signers, svm.latest_blockhash());
    svm.send_transaction(tx).unwrap();
}
fn force_state(svm: &mut LiteSVM, key: Pubkey) { let mut a = svm.get_account(&key).unwrap(); a.data[8..16].copy_from_slice(&0u64.to_le_bytes()); svm.set_account(key, a).unwrap(); }

#[test]
fn exploit() {
    let mut svm = LiteSVM::new();
    let admin = Keypair::new();
    let attacker = Keypair::new();
    let vault = Pubkey::new_unique();
    let pool_pda = Pubkey::new_unique();
    force_state(&mut svm, pool_pda);
    send(&mut svm, withdraw_ix(&attacker.pubkey()), &[&attacker]);
    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > 0);
}

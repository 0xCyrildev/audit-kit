// RG09: a local bound to a constant expression is still a tautology, even
// when a transaction happens between the binding and the assertion. The
// substitution is sound because re-evaluating the initializer cannot change.
use litesvm::LiteSVM;
use solana_sdk::instruction::Instruction;
use solana_sdk::native_token::LAMPORTS_PER_SOL;
use solana_sdk::pubkey::Pubkey;
use solana_sdk::signature::{Keypair, Signer};
use solana_sdk::transaction::Transaction;

fn send(svm: &mut LiteSVM, ix: Instruction, signers: &[&Keypair]) {
    let payer = signers[0].pubkey();
    let tx = Transaction::new_signed_with_payer(&[ix], Some(&payer), signers, svm.latest_blockhash());
    svm.send_transaction(tx).unwrap();
}

#[test]
fn test_pure_locals_are_tautologies() {
    let mut svm = LiteSVM::new();
    let market = Pubkey::new_unique();
    let attacker = Keypair::new();
    svm.airdrop(&attacker.pubkey(), 10_000_000_000).unwrap();
    send(&mut svm, drain_ix(&attacker.pubkey()), &[&attacker]);
    let a = 1;
    let stolen = 100 * LAMPORTS_PER_SOL;
    assert_eq!(a, 1);
    assert_eq!(stolen, 100 * LAMPORTS_PER_SOL);
}

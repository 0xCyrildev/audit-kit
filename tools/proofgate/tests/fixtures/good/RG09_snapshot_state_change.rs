// RG09: a snapshot taken before a transaction can legitimately differ from
// the value read after it. Comparing the two is not a tautology.
use litesvm::LiteSVM;
use solana_sdk::instruction::Instruction;
use solana_sdk::pubkey::Pubkey;
use solana_sdk::signature::{Keypair, Signer};
use solana_sdk::transaction::Transaction;

fn send_snapshot(svm: &mut LiteSVM, ix: Instruction, signers: &[&Keypair]) {
    let payer = signers[0].pubkey();
    let tx = Transaction::new_signed_with_payer(&[ix], Some(&payer), signers, svm.latest_blockhash());
    svm.send_transaction(tx).unwrap();
}

#[test]
fn test_a_rejected_deposit_leaves_the_market_unchanged() {
    let mut svm = LiteSVM::new();
    let attacker = Keypair::new();
    let market = Pubkey::new_unique();
    let market_before = svm.get_account(&market).unwrap();
    send_snapshot(&mut svm, drain_ix(&attacker.pubkey()), &[&attacker]);
    assert_eq!(svm.get_account(&market).unwrap(), market_before);
}

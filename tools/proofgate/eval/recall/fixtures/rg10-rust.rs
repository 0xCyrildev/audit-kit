use litesvm::LiteSVM;
use solana_sdk::{signature::{Keypair, Signer}, transaction::Transaction};

fn send(svm: &mut LiteSVM, signers: &[&Keypair]) {
    let tx = Transaction::new_signed_with_payer(&[], Some(&signers[0].pubkey()), signers, svm.latest_blockhash());
    svm.send_transaction(tx).unwrap();
}

#[test]
fn test_a() {
    let mut svm = LiteSVM::new();
    let attacker = Keypair::new();
    svm.airdrop(&attacker.pubkey(), 1_000).unwrap();
    let victim = solana_sdk::pubkey::Pubkey::from_str("Vault111111111111111111111111111111111111111").unwrap();
    let before = svm.get_balance(&victim).unwrap();
    send(&mut svm, &[&attacker]);
    let after = svm.get_balance(&victim).unwrap();
    assert!(after > before);
}

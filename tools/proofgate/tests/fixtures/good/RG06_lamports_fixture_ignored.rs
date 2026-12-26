// RG06: a one-lamport protocol fixture the assertion never reads. It is not a
// balance the claim uses, so it is not a balance-injection finding.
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

#[test]
fn test_one_lamport_fixture_is_not_the_claim() {
    let mut svm = LiteSVM::new();
    svm.add_program(vault::ID, include_bytes!("vault.so"));
    let attacker = Keypair::new();
    svm.airdrop(&attacker.pubkey(), 10_000_000_000).unwrap();
    let (treasury, _bump) = Pubkey::find_program_address(&[b"treasury"], &vault::ID);
    svm.set_account(
        treasury,
        Account { lamports: 1, data: vec![], owner: vault::ID, ..Default::default() },
    )
    .unwrap();

    let before = svm.get_balance(&attacker.pubkey()).unwrap();
    send(&mut svm, drain_ix(&attacker.pubkey()), &[&attacker]);
    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > before);
}

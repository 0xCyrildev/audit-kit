// RG04: the output account is a program-owned fixture the test creates in
// setup. The program then writes the effect the assertion reads. This is the
// setup write the P1 labels called a legitimate fixture, not a fabricated
// exploit effect.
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
fn test_program_writes_the_output() {
    let mut svm = LiteSVM::new();
    svm.add_program(lending::ID, include_bytes!("lending.so"));
    let attacker = Keypair::new();
    svm.airdrop(&attacker.pubkey(), 10_000_000_000).unwrap();
    let (output, _bump) =
        Pubkey::find_program_address(&[b"output", attacker.pubkey().as_ref()], &lending::ID);
    svm.set_account(
        output,
        Account { lamports: 1, data: vec![0; 64], owner: lending::ID, ..Default::default() },
    )
    .unwrap();

    send(&mut svm, borrow_ix(&attacker.pubkey(), 1_000), &[&attacker]);
    send(&mut svm, withdraw_collateral_ix(&attacker.pubkey()), &[&attacker]);
    let after = svm.get_account(&output).unwrap();
    assert_eq!(after.data[0], 1);
}

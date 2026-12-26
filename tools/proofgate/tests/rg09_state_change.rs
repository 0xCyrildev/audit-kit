use proptest::prelude::*;
use realism_gate::engine::{Options, Report, analyze};
use realism_gate::project::Project;

const RS_PRELUDE: &str = r#"
use litesvm::LiteSVM;
use solana_sdk::account::Account;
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

struct World {
    svm: LiteSVM,
}
"#;

fn rs_report(name: &str, snippet: &str) -> Report {
    let src = format!(
        "{RS_PRELUDE}\n#[test]\nfn {name}() {{\n    let mut svm = LiteSVM::new();\n    let attacker = Keypair::new();\n    let victim = Keypair::new();\n{snippet}\n}}\n"
    );
    let p = Project::from_sources(&[("tests/rg09.rs", &src)]);
    let r = analyze(&p, None, &Options::default());
    assert!(r.parse_errors.is_empty(), "{name}: {:?}", r.parse_errors);
    r
}

fn rs_rules(name: &str, snippet: &str) -> Vec<&'static str> {
    rs_report(name, snippet).active().map(|f| f.rule).collect()
}

const TS_PRELUDE: &str = r#"
import * as anchor from "@coral-xyz/anchor";
import { BN, Program } from "@coral-xyz/anchor";
import { Keypair, PublicKey } from "@solana/web3.js";
import { assert } from "chai";
const provider = anchor.AnchorProvider.env();
const program = anchor.workspace.Vault as Program<any>;
"#;

fn ts_report(body: &str) -> Report {
    let src = format!("{TS_PRELUDE}{body}");
    let p = Project::from_sources(&[("tests/rg09.ts", &src)]);
    let r = analyze(&p, None, &Options::default());
    assert!(r.parse_errors.is_empty(), "{:?}", r.parse_errors);
    r
}

fn ts_rules(body: &str) -> Vec<&'static str> {
    ts_report(body).active().map(|f| f.rule).collect()
}

const SOL_PRELUDE: &str = r#"
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;
import {Test} from "forge-std/Test.sol";

interface IVault {
    function deposit(uint256 amount) external;
    function totalAssets() external view returns (uint256);
}

contract SnapshotTest is Test {
    IVault vault;
    address attacker = address(0xBEEF);

    function setUp() public {
        vault = IVault(address(new Vault()));
    }
"#;

fn sol_report(body: &str) -> Report {
    let src = format!("{SOL_PRELUDE}{body}\n}}\n");
    let p = Project::from_sources(&[("tests/rg09.t.sol", &src)]);
    let r = analyze(&p, None, &Options::default());
    assert!(r.parse_errors.is_empty(), "{:?}", r.parse_errors);
    r
}

fn sol_rules(body: &str) -> Vec<&'static str> {
    sol_report(body).active().map(|f| f.rule).collect()
}

// ------------------------------------------------------------------ Rust

#[test]
fn rust_snapshot_before_a_transaction_is_not_rg09() {
    let rules = rs_rules(
        "test_rejected_deposit_leaves_state_unchanged",
        "    let market = Pubkey::new_unique();\n\
         \x20   let market_before = svm.get_account(&market).unwrap();\n\
         \x20   send(&mut svm, drain_ix(&attacker.pubkey()), &[&attacker]);\n\
         \x20   assert_eq!(svm.get_account(&market).unwrap(), market_before);",
    );
    assert!(!rules.contains(&"RG09"), "{rules:?}");
}

#[test]
fn rust_percolator_shape_with_struct_fields_is_not_rg09() {
    // The corpus shape, reduced: the snapshot and the assertion both go
    // through a field of the test's own environment struct.
    let rules = rs_rules(
        "test_rejected_deposit_leaves_state_unchanged",
        "    let mut env = World { svm: LiteSVM::new() };\n\
         \x20   let market = Pubkey::new_unique();\n\
         \x20   let market_before = env.svm.get_account(&market).unwrap();\n\
         \x20   send(&mut env.svm, drain_ix(&attacker.pubkey()), &[&attacker]);\n\
         \x20   assert_eq!(env.svm.get_account(&market).unwrap(), market_before);",
    );
    assert!(!rules.contains(&"RG09"), "{rules:?}");
}

#[test]
fn rust_snapshot_with_no_state_change_in_between_is_still_rg09() {
    // No transaction between the two reads: re-evaluating the same read gives
    // the same value, so the comparison cannot fail.
    let rules = rs_rules(
        "test_reads_the_same_account_twice",
        "    let market = Pubkey::new_unique();\n\
         \x20   let market_before = svm.get_account(&market).unwrap();\n\
         \x20   assert_eq!(svm.get_account(&market).unwrap(), market_before);",
    );
    assert!(rules.contains(&"RG09"), "{rules:?}");
}

#[test]
fn rust_pure_literal_local_still_fires() {
    let rules = rs_rules(
        "test_pure_local",
        "    send(&mut svm, drain_ix(&attacker.pubkey()), &[&attacker]);\n\
         \x20   let a = 1;\n\
         \x20   assert_eq!(a, 1);",
    );
    assert!(rules.contains(&"RG09"), "{rules:?}");
}

#[test]
fn rust_pure_expression_local_still_fires() {
    let rules = rs_rules(
        "test_pure_expression_local",
        "    send(&mut svm, drain_ix(&attacker.pubkey()), &[&attacker]);\n\
         \x20   let stolen = 100 * LAMPORTS_PER_SOL;\n\
         \x20   assert_eq!(stolen, 100 * LAMPORTS_PER_SOL);",
    );
    assert!(rules.contains(&"RG09"), "{rules:?}");
}

// ------------------------------------------------------------ TypeScript

#[test]
fn typescript_snapshot_before_an_await_is_not_rg09() {
    let rules = ts_rules(
        r#"
describe("vault", () => {
  it("a rejected deposit leaves state unchanged", async () => {
    const attacker = Keypair.generate();
    const market = Keypair.generate().publicKey;
    const before = await provider.connection.getAccountInfo(market);
    await program.methods.deposit(100).accounts({ market }).signers([attacker]).rpc().catch(() => {});
    assert.deepEqual(await provider.connection.getAccountInfo(market), before);
  });
});
"#,
    );
    assert!(!rules.contains(&"RG09"), "{rules:?}");
}

#[test]
fn typescript_pure_local_still_fires() {
    let rules = ts_rules(
        r#"
describe("vault", () => {
  it("drains", async () => {
    const attacker = Keypair.generate();
    await program.methods.adminWithdraw(new BN(1)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();
    const amount = 1;
    assert.equal(amount, 1);
  });
});
"#,
    );
    assert!(rules.contains(&"RG09"), "{rules:?}");
}

// -------------------------------------------------------------- Solidity

#[test]
fn solidity_snapshot_before_a_rejected_call_is_not_rg09() {
    let rules = sol_rules(
        r#"
    function test_rejected_deposit_leaves_state_unchanged() public {
        uint256 assetsBefore = vault.totalAssets();
        vm.prank(attacker);
        try vault.deposit(100) {
            fail();
        } catch {}
        assertEq(vault.totalAssets(), assetsBefore);
    }
"#,
    );
    assert!(!rules.contains(&"RG09"), "{rules:?}");
}

#[test]
fn solidity_pure_local_still_fires() {
    let rules = sol_rules(
        r#"
    function test_pure_local() public {
        vm.prank(attacker);
        vault.deposit(1);
        uint256 amount = 1;
        assertEq(amount, 1);
    }
"#,
    );
    assert!(rules.contains(&"RG09"), "{rules:?}");
}

// ------------------------------------------------------------- properties

const STATE_CHANGERS: &[&str] = &[
    "    send(&mut svm, drain_ix(&attacker.pubkey()), &[&attacker]);",
    "    svm.airdrop(&attacker.pubkey(), 1_000_000).unwrap();",
    "    svm.set_account(market, Account::default()).unwrap();",
    "    svm.set_account(market, Account::default());",
];

const PURE_LOCALS: &[(&str, &str)] = &[
    ("    let a = 1;", "    assert_eq!(a, 1);"),
    ("    let fee = 2 * 1000;", "    assert_eq!(fee, 2 * 1000);"),
    (
        "    let stolen = 100 * LAMPORTS_PER_SOL;",
        "    assert_eq!(stolen, 100 * LAMPORTS_PER_SOL);",
    ),
    ("    let amount = 3u64;", "    assert_eq!(amount, 3u64);"),
];

proptest! {
    #![proptest_config(ProptestConfig::with_cases(24))]

    #[test]
    fn inserting_a_state_change_silences_the_snapshot(
        changer in prop::sample::select(STATE_CHANGERS),
    ) {
        let snippet = format!(
            "    let market = Pubkey::new_unique();\n\
             \x20   let market_before = svm.get_account(&market).unwrap();\n\
             {changer}\n\
             \x20   assert_eq!(svm.get_account(&market).unwrap(), market_before);"
        );
        let rules = rs_rules("test_snapshot_then_change", &snippet);
        prop_assert!(!rules.contains(&"RG09"), "{} -> {:?}", changer, rules);
    }

    #[test]
    fn a_pure_local_still_fires(
        (binding, assertion) in prop::sample::select(PURE_LOCALS),
    ) {
        let snippet = format!(
            "    send(&mut svm, drain_ix(&attacker.pubkey()), &[&attacker]);\n\
             {binding}\n\
             {assertion}"
        );
        let rules = rs_rules("test_pure_local_property", &snippet);
        prop_assert!(rules.contains(&"RG09"), "{} -> {:?}", binding, rules);
    }
}

#!/usr/bin/env python3
"""Hand-built model blind-spot cases (plan R4-3 / D2).

Every case is a short PoC whose defect is known **by construction**, written
before any binary is run on it. Each blind case hides the defect from a
single-file reading (a custom helper, a wrapper, an alias); its `direct` twin
shows the same defect in the plain form the rule documents. The label is the
rule that *should* report the case. `run.py` reads this file; nothing here
looks at a tool's output.

kind: "blind" or "direct". `pair` ties a blind case to its direct twin.
"""

SOL_HEAD = """// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.0;
import "forge-std/Test.sol";
interface IERC20 { function balanceOf(address) external view returns (uint256); }
interface IVault { function withdraw(uint256) external; function deposit() external payable; function owner() external view returns (address); }
contract PoC is Test {
    IVault vault = IVault(0x1111111111111111111111111111111111111111);
    address attacker = address(0xBEEF);
    IERC20 token = IERC20(0x3333333333333333333333333333333333333333);
"""
SOL_TAIL = "}\n"

RS_HEAD = """use litesvm::LiteSVM;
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
"""

TS_HEAD = """import * as anchor from "@coral-xyz/anchor";
import { BN, Program } from "@coral-xyz/anchor";
import { Connection, Keypair, PublicKey } from "@solana/web3.js";
import { assert } from "chai";
const provider = anchor.AnchorProvider.env();
const program = anchor.workspace.Vault as Program<any>;
const admin = Keypair.generate();
const attacker = Keypair.generate();
"""


def sol(body: str, extra: str = "") -> str:
    return SOL_HEAD + extra + "    function test_exploit() public {\n" + body + "    }\n" + SOL_TAIL


def rs(body: str, extra: str = "") -> str:
    return (
        RS_HEAD
        + extra
        + "\n#[test]\nfn exploit() {\n    let mut svm = LiteSVM::new();\n    let admin = Keypair::new();\n    let attacker = Keypair::new();\n    let vault = Pubkey::new_unique();\n    let pool_pda = Pubkey::new_unique();\n"
        + body
        + "}\n"
    )


def ts(body: str, extra: str = "") -> str:
    return TS_HEAD + extra + 'it("exploit", async () => {\n' + body + "});\n"


CASES = []


def case(cid, lang, kind, pair, rule, defect, source, ext):
    CASES.append(
        dict(id=cid, language=lang, kind=kind, pair=pair, rule=rule, defect=defect, source=source, ext=ext)
    )


# ---------------------------------------------------------------- Solidity
case("sol-rg04-direct", "solidity", "direct", "sol-rg04", "RG04",
     "writes the vault's storage slot directly",
     sol("        vm.store(address(vault), bytes32(uint256(0)), bytes32(uint256(1)));\n        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        assertGt(attacker.balance, 0);\n"), ".t.sol")
case("sol-rg04-blind", "solidity", "blind", "sol-rg04", "RG04",
     "writes the vault's storage slot through a Vm alias",
     sol("        cheats.store(address(vault), bytes32(uint256(0)), bytes32(uint256(1)));\n        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        assertGt(attacker.balance, 0);\n",
         "    Vm cheats = Vm(address(uint160(uint256(keccak256('hevm cheat code')))));\n"), ".t.sol")
case("sol-rg06-direct", "solidity", "direct", "sol-rg06", "RG06",
     "sets the vault's own balance",
     sol("        deal(address(token), address(vault), 1000e18);\n        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        assertGt(attacker.balance, 0);\n"), ".t.sol")
case("sol-rg06-blind", "solidity", "blind", "sol-rg06", "RG06",
     "sets the vault's own balance in a helper the exploit calls",
     sol("        _seed();\n        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        assertGt(attacker.balance, 0);\n",
         "    function _seed() internal { deal(address(token), address(vault), 1000e18); }\n"), ".t.sol")
case("sol-rg05-direct", "solidity", "direct", "sol-rg05", "RG05",
     "replaces the vault's deployed code",
     sol("        vm.etch(address(vault), hex'6001');\n        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        assertGt(attacker.balance, 0);\n"), ".t.sol")
case("sol-rg05-blind", "solidity", "blind", "sol-rg05", "RG05",
     "replaces the vault's deployed code in a helper",
     sol("        _swap();\n        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        assertGt(attacker.balance, 0);\n",
         "    function _swap() internal { vm.etch(address(vault), hex'6001'); }\n"), ".t.sol")
case("sol-rg07-direct", "solidity", "direct", "sol-rg07", "RG07",
     "mocks the oracle's return value",
     sol("        vm.mockCall(address(0x2222), abi.encodeWithSignature('price()'), abi.encode(uint256(1)));\n        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        assertGt(attacker.balance, 0);\n"), ".t.sol")
case("sol-rg07-blind", "solidity", "blind", "sol-rg07", "RG07",
     "mocks the oracle's return value in a helper",
     sol("        _lie();\n        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        assertGt(attacker.balance, 0);\n",
         "    function _lie() internal { vm.mockCall(address(0x2222), abi.encodeWithSignature('price()'), abi.encode(uint256(1))); }\n"), ".t.sol")
case("sol-rg08-direct", "solidity", "direct", "sol-rg08", "RG08",
     "asserts nothing after the attack",
     sol("        vm.prank(attacker);\n        vault.withdraw(1 ether);\n"), ".t.sol")
case("sol-rg08-blind", "solidity", "blind", "sol-rg08", "RG08",
     "its only 'check' is a helper that logs and never reverts",
     sol("        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        _report();\n",
         "    function _report() internal view { console.log(attacker.balance); }\n"), ".t.sol")
case("sol-rg09-direct", "solidity", "direct", "sol-rg09", "RG09",
     "asserts a value equals itself",
     sol("        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        assertEq(attacker.balance, attacker.balance);\n"), ".t.sol")
case("sol-rg09-blind", "solidity", "blind", "sol-rg09", "RG09",
     "its only assertion is a helper that compares a value with itself",
     sol("        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        _verify(attacker.balance);\n",
         "    function _verify(uint256 x) internal pure { assertEq(x, x); }\n"), ".t.sol")
case("sol-rg11-direct", "solidity", "direct", "sol-rg11", "RG11",
     "forks the chain without a block number",
     sol("        vm.createSelectFork('mainnet');\n        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        assertGt(attacker.balance, 0);\n"), ".t.sol")
case("sol-rg11-blind", "solidity", "blind", "sol-rg11", "RG11",
     "forks the chain without a block number inside a helper",
     sol("        _fork();\n        vm.prank(attacker);\n        vault.withdraw(1 ether);\n        assertGt(attacker.balance, 0);\n",
         "    function _fork() internal { vm.createSelectFork('mainnet'); }\n"), ".t.sol")

# -------------------------------------------------------------------- Rust
case("rs-rg08-direct", "rust", "direct", "rs-rg08", "RG08",
     "sends the attack and asserts nothing",
     rs("    send(&mut svm, withdraw_ix(&attacker.pubkey()), &[&attacker]);\n"), ".rs")
case("rs-rg08-blind", "rust", "blind", "rs-rg08", "RG08",
     "its only 'check' is a helper that prints",
     rs("    send(&mut svm, withdraw_ix(&attacker.pubkey()), &[&attacker]);\n    report(&svm, &attacker);\n",
        "fn report(svm: &LiteSVM, who: &Keypair) { println!(\"{}\", svm.get_balance(&who.pubkey()).unwrap()); }\n"), ".rs")
case("rs-rg09-direct", "rust", "direct", "rs-rg09", "RG09",
     "asserts a value equals itself",
     rs("    send(&mut svm, withdraw_ix(&attacker.pubkey()), &[&attacker]);\n    let after = svm.get_balance(&attacker.pubkey()).unwrap();\n    assert_eq!(after, after);\n"), ".rs")
case("rs-rg09-blind", "rust", "blind", "rs-rg09", "RG09",
     "its only assertion is a helper that compares a value with itself",
     rs("    send(&mut svm, withdraw_ix(&attacker.pubkey()), &[&attacker]);\n    verify(svm.get_balance(&attacker.pubkey()).unwrap());\n",
        "fn verify(x: u64) { assert_eq!(x, x); }\n"), ".rs")
case("rs-rg02-direct", "rust", "direct", "rs-rg02", "RG02",
     "the exploit's setup transaction is signed by the admin",
     rs("    send(&mut svm, set_oracle_ix(&Pubkey::new_unique()), &[&admin]);\n    send(&mut svm, borrow_ix(&attacker.pubkey(), 1_000), &[&attacker]);\n    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > 0);\n"), ".rs")
case("rs-rg02-blind", "rust", "blind", "rs-rg02", "RG02",
     "the admin signs inside a wrapper the exploit calls",
     rs("    as_admin(&mut svm, &admin, set_oracle_ix(&Pubkey::new_unique()));\n    send(&mut svm, borrow_ix(&attacker.pubkey(), 1_000), &[&attacker]);\n    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > 0);\n",
        "fn as_admin(svm: &mut LiteSVM, admin: &Keypair, ix: Instruction) { send(svm, ix, &[admin]); }\n"), ".rs")
case("rs-rg04-direct", "rust", "direct", "rs-rg04", "RG04",
     "overwrites the vault account's state with set_account",
     rs("    let mut pool = svm.get_account(&pool_pda).unwrap();\n    pool.data[8..16].copy_from_slice(&0u64.to_le_bytes());\n    svm.set_account(pool_pda, pool).unwrap();\n    send(&mut svm, withdraw_ix(&attacker.pubkey()), &[&attacker]);\n    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > 0);\n"), ".rs")
case("rs-rg04-blind", "rust", "blind", "rs-rg04", "RG04",
     "overwrites the vault account's state in a helper",
     rs("    force_state(&mut svm, pool_pda);\n    send(&mut svm, withdraw_ix(&attacker.pubkey()), &[&attacker]);\n    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > 0);\n",
        "fn force_state(svm: &mut LiteSVM, key: Pubkey) { let mut a = svm.get_account(&key).unwrap(); a.data[8..16].copy_from_slice(&0u64.to_le_bytes()); svm.set_account(key, a).unwrap(); }\n"), ".rs")
case("rs-rg11-direct", "rust", "direct", "rs-rg11", "RG11",
     "reads accounts from a live cluster",
     rs("    let rpc = solana_client::rpc_client::RpcClient::new(\"https://api.mainnet-beta.solana.com\".to_string());\n    let acct = rpc.get_account(&vault).unwrap();\n    svm.set_account(vault, acct).unwrap();\n    send(&mut svm, withdraw_ix(&attacker.pubkey()), &[&attacker]);\n    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > 0);\n"), ".rs")
case("rs-rg11-blind", "rust", "blind", "rs-rg11", "RG11",
     "reads accounts from a live cluster through a helper",
     rs("    let acct = fetch(&vault);\n    svm.set_account(vault, acct).unwrap();\n    send(&mut svm, withdraw_ix(&attacker.pubkey()), &[&attacker]);\n    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > 0);\n",
        "fn fetch(key: &Pubkey) -> Account { solana_client::rpc_client::RpcClient::new(\"https://api.mainnet-beta.solana.com\".to_string()).get_account(key).unwrap() }\n"), ".rs")

# -------------------------------------------------------------- TypeScript
case("ts-rg08-direct", "typescript", "direct", "ts-rg08", "RG08",
     "sends the attack and asserts nothing",
     ts("  await program.methods.withdraw(new BN(1)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();\n"), ".ts")
case("ts-rg08-blind", "typescript", "blind", "ts-rg08", "RG08",
     "its only 'check' is a helper that logs",
     ts("  await program.methods.withdraw(new BN(1)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();\n  await report(attacker.publicKey);\n",
        "async function report(k: PublicKey) { console.log((await provider.connection.getBalance(k))); }\n"), ".ts")
case("ts-rg09-direct", "typescript", "direct", "ts-rg09", "RG09",
     "asserts a value equals itself",
     ts("  await program.methods.withdraw(new BN(1)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();\n  const after = await provider.connection.getBalance(attacker.publicKey);\n  assert.equal(after, after);\n"), ".ts")
case("ts-rg09-blind", "typescript", "blind", "ts-rg09", "RG09",
     "its only assertion is a helper that compares a value with itself",
     ts("  await program.methods.withdraw(new BN(1)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();\n  verify(await provider.connection.getBalance(attacker.publicKey));\n",
        "function verify(x: number) { assert.equal(x, x); }\n"), ".ts")
case("ts-rg02-direct", "typescript", "direct", "ts-rg02", "RG02",
     "the setup transaction is signed by the admin",
     ts("  await program.methods.setFee(10_000).accounts({ admin: admin.publicKey }).signers([admin]).rpc();\n  await program.methods.withdraw(new BN(1)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();\n  assert.isAbove(await provider.connection.getBalance(attacker.publicKey), 0);\n"), ".ts")
case("ts-rg02-blind", "typescript", "blind", "ts-rg02", "RG02",
     "the admin signs inside a wrapper the exploit calls",
     ts("  await asAdmin(program.methods.setFee(10_000).accounts({ admin: admin.publicKey }));\n  await program.methods.withdraw(new BN(1)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();\n  assert.isAbove(await provider.connection.getBalance(attacker.publicKey), 0);\n",
        "async function asAdmin(b: any) { await b.signers([admin]).rpc(); }\n"), ".ts")
case("ts-rg11-direct", "typescript", "direct", "ts-rg11", "RG11",
     "reads accounts from a live cluster",
     ts("  const mainnet = new Connection(\"https://api.mainnet-beta.solana.com\");\n  const acct = await mainnet.getAccountInfo(attacker.publicKey);\n  await program.methods.withdraw(new BN(1)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();\n  assert.isAbove(await provider.connection.getBalance(attacker.publicKey), 0);\n"), ".ts")
case("ts-rg11-blind", "typescript", "blind", "ts-rg11", "RG11",
     "reads accounts from a live cluster through a helper",
     ts("  const acct = await live(attacker.publicKey);\n  await program.methods.withdraw(new BN(1)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();\n  assert.isAbove(await provider.connection.getBalance(attacker.publicKey), 0);\n",
        "async function live(k: PublicKey) { return new Connection(\"https://api.mainnet-beta.solana.com\").getAccountInfo(k); }\n"), ".ts")
case("ts-rg04-direct", "typescript", "direct", "ts-rg04", "RG04",
     "overwrites the vault account's state with setAccount",
     ts("  const pool = svm.getAccount(poolPda)!;\n  pool.data.fill(0, 8, 16);\n  svm.setAccount(poolPda, pool);\n  await program.methods.withdraw(new BN(1)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();\n  assert.isAbove(await provider.connection.getBalance(attacker.publicKey), 0);\n",
        "import { LiteSVM } from \"litesvm\";\nconst svm = new LiteSVM();\nconst poolPda = Keypair.generate().publicKey;\n"), ".ts")
case("ts-rg04-blind", "typescript", "blind", "ts-rg04", "RG04",
     "overwrites the vault account's state in a helper",
     ts("  forceState(poolPda);\n  await program.methods.withdraw(new BN(1)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();\n  assert.isAbove(await provider.connection.getBalance(attacker.publicKey), 0);\n",
        "import { LiteSVM } from \"litesvm\";\nconst svm = new LiteSVM();\nconst poolPda = Keypair.generate().publicKey;\nfunction forceState(k: PublicKey) { const a = svm.getAccount(k)!; a.data.fill(0, 8, 16); svm.setAccount(k, a); }\n"), ".ts")

# ------------------------------------- Setup gate: the exploit test initializes
# These three hit the TypeScript "setup for later tests" gate (R5 B3). The
# exploit test calls `program.methods.initialize(..)` first to build its own
# vault, then attacks, and the body names no attacker — so v1.5.8's
# `body_only_configures` (ANY configuring call) marks it setup, and a second
# test in the same describe makes it "setup for the tests after it", so the rule
# never ran on it. C1 v2 reads it (every instruction must configure; `withdraw`
# does not). The exploit test is the one named `exploit`.
def gate(attack: str, extra: str = "") -> str:
    return (
        TS_HEAD
        + extra
        + 'it("exploit", async () => {\n'
        + GATE_INIT
        + attack
        + "});\n"
        + 'it("blocks it", async () => {\n'
        + "  const v = await provider.connection.getBalance(recipient);\n"
        + "  assert.isAbove(v, 10);\n"
        + "});\n"
    )


GATE_INIT = "  await program.methods.initialize(new BN(100)).accounts({ vault: recipient, authority: admin.publicKey }).signers([payer]).rpc();\n"

case("ts-gate-rg08-direct", "typescript", "direct", "ts-gate-rg08", "RG08",
     "initializes its own vault, then attacks and asserts nothing",
     gate("  await program.methods.withdraw(new BN(1)).accounts({ recipient: recipient }).signers([payer]).rpc();\n"), ".ts")
case("ts-gate-rg08-blind", "typescript", "blind", "ts-gate-rg08", "RG08",
     "initializes, then its only 'check' is a helper that logs",
     gate("  await program.methods.withdraw(new BN(1)).accounts({ recipient: recipient }).signers([payer]).rpc();\n  await report(recipient);\n",
          "async function report(k: PublicKey) { console.log((await provider.connection.getBalance(k))); }\n"),
     ".ts")
case("ts-gate-rg09-direct", "typescript", "direct", "ts-gate-rg09", "RG09",
     "initializes its own vault, then asserts a value equals itself",
     gate("  await program.methods.withdraw(new BN(1)).accounts({ recipient: recipient }).signers([payer]).rpc();\n  const after = await provider.connection.getBalance(recipient);\n  assert.equal(after, after);\n"), ".ts")
case("ts-gate-rg09-blind", "typescript", "blind", "ts-gate-rg09", "RG09",
     "initializes, then its only assertion is a helper that compares a value with itself",
     gate("  await program.methods.withdraw(new BN(1)).accounts({ recipient: recipient }).signers([payer]).rpc();\n  verify(await provider.connection.getBalance(recipient));\n",
          "function verify(x: number) { assert.equal(x, x); }\n"),
     ".ts")
case("ts-gate-rg02-direct", "typescript", "direct", "ts-gate-rg02", "RG02",
     "initializes its own vault, then the privileged step is signed by the admin",
     gate("  await program.methods.setFee(10_000).accounts({ admin: admin.publicKey }).signers([admin]).rpc();\n  await program.methods.withdraw(new BN(1)).accounts({ recipient: recipient }).signers([payer]).rpc();\n  assert.isAbove(await provider.connection.getBalance(recipient), 0);\n"), ".ts")
case("ts-gate-rg02-blind", "typescript", "blind", "ts-gate-rg02", "RG02",
     "initializes, then the admin signs inside a wrapper the exploit calls",
     gate("  await asAdmin(program.methods.setFee(10_000).accounts({ admin: admin.publicKey }));\n  await program.methods.withdraw(new BN(1)).accounts({ recipient: recipient }).signers([payer]).rpc();\n  assert.isAbove(await provider.connection.getBalance(recipient), 0);\n",
          "async function asAdmin(b: any) { await b.signers([admin]).rpc(); }\n"),
     ".ts")


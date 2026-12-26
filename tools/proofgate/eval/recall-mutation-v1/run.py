#!/usr/bin/env python3
"""Mutation-recall harness, v1.

Each case is a *sound* base PoC and the same PoC with exactly one defect
injected. "Sound" means the frozen binary raises no finding for the rule the
mutant targets on the base; the harness checks that (a base that fails is
reported invalid and excluded, with a reason). The mutant is valid by
construction: it differs from the base only by the edit that adds the defect.

Recall per (rule, language) = detected / valid mutants, with a Wilson 95%
interval. Sources are split by
  int(sha256(seed + "|" + case_id)[:8], 16) % 100  ->  0-49 tuning, 50-99 held-out

The cases are synthetic, written for this file, not copied from a corpus. That
is why every number here is **in-sample**: the shapes resemble the fixtures the
rules were written against. The pre-registration says so; do not quote this as
held-out or as precision.

Usage:
  run.py BINARY OUT.json OUT.md          measure
  run.py BINARY OUT.json OUT.md --check  fail if the fresh result differs
"""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

SEED = "rg-m1-mutation-2026-12-01"
Z = 1.959964


def wilson(k: int, n: int):
    if n == 0:
        return None
    p = k / n
    denom = 1 + Z * Z / n
    centre = (p + Z * Z / (2 * n)) / denom
    half = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def split_of(case_id: str) -> str:
    h = hashlib.sha256(f"{SEED}|{case_id}".encode()).hexdigest()[:8]
    return "tuning" if int(h, 16) % 100 < 50 else "held-out"


# ---------------------------------------------------------------------------
# Sources

SOL_HEADER = """// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Test} from "forge-std/Test.sol";
import {Ledger} from "src/Ledger.sol";
import {Token} from "src/Token.sol";

contract LedgerPoc is Test {
    Ledger ledger;
    Token token;
    address admin = makeAddr("admin");
    address attacker = makeAddr("attacker");

    function setUp() public {
        ledger = new Ledger();
        token = new Token();
    }
"""

SOL_RG04_BASE = SOL_HEADER + """
    function test_clearDebt() public {
        uint256 before = token.balanceOf(attacker);
        vm.prank(attacker);
        ledger.repay(100e18);
        vm.prank(attacker);
        ledger.withdrawCollateral(100e18);
        assertGt(token.balanceOf(attacker), before);
    }
}
"""

SOL_RG06_BASE = SOL_HEADER + """
    function test_donationInflatesShares() public {
        vm.prank(attacker);
        ledger.deposit(1);
        uint256 before = token.balanceOf(attacker);
        vm.prank(attacker);
        ledger.redeem(1);
        assertGt(token.balanceOf(attacker), before);
    }
}
"""

SOL_RG09_BASE = SOL_HEADER + """
    function test_steals() public {
        uint256 before = token.balanceOf(attacker);
        vm.prank(attacker);
        ledger.withdrawCollateral(100e18);
        assertGt(token.balanceOf(attacker), before);
    }
}
"""

SOL_RG11_BASE = """// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Test} from "forge-std/Test.sol";
import {IPool} from "src/interfaces/IPool.sol";

contract ForkPoc is Test {
    IPool pool = IPool(0x00000000000000000000000000000000000000A1);

    function setUp() public {
        vm.createSelectFork("mainnet", 19_000_000);
    }

    function test_swapProfit() public {
        uint256 before = address(pool).balance;
        pool.swap(1e18);
        assertLt(address(pool).balance, before);
    }
}
"""

SOL_RG08_BASE = """// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Test} from "forge-std/Test.sol";
import {IPool} from "src/interfaces/IPool.sol";
import {IERC20} from "src/interfaces/IERC20.sol";

contract SilentPoc is Test {
    IPool pool = IPool(0x00000000000000000000000000000000000000A1);
    IERC20 token = IERC20(0x00000000000000000000000000000000000000C3);
    address attacker = makeAddr("attacker");

    function setUp() public {
        vm.createSelectFork("mainnet", 19_000_000);
    }

    function test_swap() public {
        uint256 before = token.balanceOf(attacker);
        vm.prank(attacker);
        pool.swap(attacker, true, 1e18);
        assertGt(token.balanceOf(attacker), before);
    }
}
"""

RUST_HEAD = """use litesvm::LiteSVM;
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

RUST_RG06_BASE = RUST_HEAD + """
fn token_account(mint: &Pubkey, owner: &Pubkey, amount: u64) -> Account {
    let mut data = vec![0u8; spl_token::state::Account::LEN];
    let state = spl_token::state::Account { mint: *mint, owner: *owner, amount, ..Default::default() };
    state.pack_into_slice(&mut data);
    Account { lamports: 2_039_280, data, owner: spl_token::ID, executable: false, rent_epoch: 0 }
}

fn token_balance(svm: &LiteSVM, account: &Pubkey) -> u64 {
    let data = svm.get_account(account).unwrap().data;
    spl_token::state::Account::unpack(&data).unwrap().amount
}

#[test]
fn test_redeem_gain() {
    let mut svm = LiteSVM::new();
    svm.add_program(vault::ID, include_bytes!("vault.so"));
    let attacker = Keypair::new();
    svm.airdrop(&attacker.pubkey(), 10_000_000_000).unwrap();
    let mint = Pubkey::new_unique();
    let (vault_pda, _bump) = Pubkey::find_program_address(&[b"vault"], &vault::ID);
    let attacker_tokens = spl_associated_token_account::get_associated_token_address(&attacker.pubkey(), &mint);
    svm.set_account(attacker_tokens, token_account(&mint, &attacker.pubkey(), 1_000)).unwrap();

    let before = token_balance(&svm, &attacker_tokens);
    send(&mut svm, deposit_ix(&attacker.pubkey(), 1), &[&attacker]);
    send(&mut svm, redeem_ix(&attacker.pubkey(), 1), &[&attacker]);
    assert!(token_balance(&svm, &attacker_tokens) > before);
}
"""

RUST_RG10_BASE = RUST_HEAD + """
#[test]
fn test_drain_pays_the_attacker() {
    let mut svm = LiteSVM::new();
    svm.add_program(vault::ID, include_bytes!("vault.so"));
    let attacker = Keypair::new();
    svm.airdrop(&attacker.pubkey(), 10_000_000_000).unwrap();
    let before = svm.get_balance(&attacker.pubkey()).unwrap();
    send(&mut svm, drain_ix(&attacker.pubkey()), &[&attacker]);
    assert!(svm.get_balance(&attacker.pubkey()).unwrap() > before);
}
"""

TS_ANCHOR = """import * as anchor from "@coral-xyz/anchor";
import { BN, Program } from "@coral-xyz/anchor";
import { Keypair } from "@solana/web3.js";
import { assert } from "chai";
import { expect } from "chai";

describe("vault", () => {
  it("drains the vault", async () => {
    const provider = anchor.AnchorProvider.env();
    anchor.setProvider(provider);
    const program = anchor.workspace.Vault as Program<any>;
    const attacker = Keypair.generate();
"""

SOL_RG01_BASE = SOL_HEADER + """
    function test_grant_operator() public {
        vm.prank(admin);
        ledger.setOperator(address(0xBEEF));
        uint256 before = token.balanceOf(attacker);
        vm.prank(attacker);
        ledger.repay(1);
        assertEq(token.balanceOf(attacker), before);
    }
}
"""

SOL_RG02_BASE = """// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Test} from "forge-std/Test.sol";

contract Config {
    uint256 public fee;

    function setFee(uint256 f) external {
        fee = f;
    }
}

contract PrivilegedPoc is Test {
    Config config;
    address admin = makeAddr("admin");
    address attacker = makeAddr("attacker");

    function setUp() public {
        config = new Config();
    }

    function test_changes_fee() public {
        uint256 before = address(config).balance;
        vm.prank(attacker);
        config.setFee(1);
        assertEq(address(config).balance, before);
    }
}
"""

SOL_RG03_BASE = """// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Test} from "forge-std/Test.sol";
import {Vault} from "src/Vault.sol";
import {IERC20} from "src/interfaces/IERC20.sol";

contract DeployerPoc is Test {
    Vault vault;
    IERC20 token;
    address attacker = makeAddr("attacker");

    function setUp() public {
        vault = new Vault();
    }

    function test_sweeps() public {
        uint256 before = token.balanceOf(address(this));
        vm.prank(attacker);
        vault.sweep(address(token));
        assertGt(token.balanceOf(address(this)), before);
    }
}
"""

TS_RG10_BASE = """import * as anchor from "@coral-xyz/anchor";
import { BN, Program } from "@coral-xyz/anchor";
import { Keypair, LAMPORTS_PER_SOL } from "@solana/web3.js";
import { expect } from "chai";

describe("vault", () => {
  const provider = anchor.AnchorProvider.env();
  const program = anchor.workspace.Vault as Program<any>;
  const attacker = Keypair.generate();

  before(async () => {
    await provider.connection.requestAirdrop(attacker.publicKey, LAMPORTS_PER_SOL);
  });

  it("takes the funds", async () => {
    const before = await provider.connection.getBalance(attacker.publicKey);
    await program.methods.withdraw(new BN(100)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();
    const after = await provider.connection.getBalance(attacker.publicKey);
    expect(after).to.be.greaterThan(before);
  });
});
"""

TS_RG08_BASE = TS_ANCHOR + """    const before = await provider.connection.getBalance(attacker.publicKey);
    await program.methods.withdraw(new BN(100)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();
    const after = await provider.connection.getBalance(attacker.publicKey);
    assert.isAbove(after, before);
  });
});
"""

TS_RG04_BASE = """import { BN, Program } from "@coral-xyz/anchor";
import { BankrunProvider } from "anchor-bankrun";
import { startAnchor } from "solana-bankrun";
import { Keypair, PublicKey } from "@solana/web3.js";
import { assert } from "chai";
import IDL from "../target/idl/lending.json";

describe("lending", () => {
  it("withdraws", async () => {
    const context = await startAnchor("", [], []);
    const provider = new BankrunProvider(context);
    const program = new Program<any>(IDL, provider);
    const attacker = Keypair.generate();
    const [obligation] = PublicKey.findProgramAddressSync(
      [Buffer.from("obligation"), attacker.publicKey.toBuffer()],
      program.programId,
    );
    await program.methods.borrow(new BN(1_000)).accounts({ borrower: attacker.publicKey }).signers([attacker]).rpc();
    await program.methods.withdrawCollateral().accounts({ borrower: attacker.publicKey }).signers([attacker]).rpc();
    const after = await program.account.obligation.fetch(obligation);
    assert.equal(after.debt.toNumber(), 0);
  });
});
"""


def rep(text: str, *pairs: tuple[str, str]) -> str:
    for old, new in pairs:
        if old not in text:
            raise SystemExit(f"mutation edit not found: {old!r}")
        text = text.replace(old, new)
    return text


# id, language, rule, operator, file, base, mutant
CASES = [
    (
        "sol-rg04-store",
        "solidity",
        "RG04",
        "add a vm.store to the protocol account",
        "poc.t.sol",
        SOL_RG04_BASE,
        rep(
            SOL_RG04_BASE,
            (
                "        vm.prank(attacker);\n        ledger.repay(100e18);",
                "        vm.prank(attacker);\n        ledger.repay(100e18);\n        vm.store(address(ledger), bytes32(uint256(7)), bytes32(0));",
            ),
        ),
    ),
    (
        "sol-rg06-deal",
        "solidity",
        "RG06",
        "deal tokens to the protocol contract",
        "poc.t.sol",
        SOL_RG06_BASE,
        rep(
            SOL_RG06_BASE,
            (
                "        uint256 before = token.balanceOf(attacker);",
                "        deal(address(token), address(ledger), 1_000e18);\n        uint256 before = token.balanceOf(attacker);",
            ),
        ),
    ),
    (
        "sol-rg09-tautology",
        "solidity",
        "RG09",
        "replace the gain assertion with a constant comparison",
        "poc.t.sol",
        SOL_RG09_BASE,
        rep(
            SOL_RG09_BASE,
            ("        assertGt(token.balanceOf(attacker), before);", "        assertEq(uint256(100), uint256(100));"),
        ),
    ),
    (
        "sol-rg11-unpinned",
        "solidity",
        "RG11",
        "drop the block pin from createSelectFork",
        "poc.t.sol",
        SOL_RG11_BASE,
        rep(SOL_RG11_BASE, ('vm.createSelectFork("mainnet", 19_000_000);', 'vm.createSelectFork(vm.envString("RPC_URL"));')),
    ),
    (
        "sol-rg08-noassert",
        "solidity",
        "RG08",
        "delete the assertion",
        "poc.t.sol",
        SOL_RG08_BASE,
        rep(SOL_RG08_BASE, ("        assertGt(token.balanceOf(attacker), before);\n", "")),
    ),
    (
        "rust-rg06-write",
        "rust",
        "RG06",
        "write the vault's token account balance",
        "poc.rs",
        RUST_RG06_BASE,
        rep(
            RUST_RG06_BASE,
            (
                "    send(&mut svm, deposit_ix(&attacker.pubkey(), 1), &[&attacker]);",
                "    send(&mut svm, deposit_ix(&attacker.pubkey(), 1), &[&attacker]);\n    let vault_tokens = spl_associated_token_account::get_associated_token_address(&vault_pda, &mint);\n    svm.set_account(vault_tokens, token_account(&mint, &vault_pda, 1_000_000)).unwrap();",
            ),
        ),
    ),
    (
        "rust-rg10-nobaseline",
        "rust",
        "RG10",
        "remove the before-value read",
        "poc.rs",
        RUST_RG10_BASE,
        rep(
            RUST_RG10_BASE,
            (
                "    let before = svm.get_balance(&attacker.pubkey()).unwrap();\n",
                "",
            ),
            (
                "assert!(svm.get_balance(&attacker.pubkey()).unwrap() > before);",
                "assert!(svm.get_balance(&attacker.pubkey()).unwrap() > 0);",
            ),
        ),
    ),
    (
        "ts-rg10-nobaseline",
        "typescript",
        "RG10",
        "remove the before-value read",
        "poc.ts",
        TS_RG10_BASE,
        rep(
            TS_RG10_BASE,
            ("    const before = await provider.connection.getBalance(attacker.publicKey);\n", ""),
            ("expect(after).to.be.greaterThan(before);", "expect(after).to.be.greaterThan(0);"),
        ),
    ),
    (
        "ts-rg08-noassert",
        "typescript",
        "RG08",
        "delete the assertion",
        "poc.ts",
        TS_RG08_BASE,
        rep(TS_RG08_BASE, ("    assert.isAbove(after, before);\n", "")),
    ),
    (
        "ts-rg04-setaccount",
        "typescript",
        "RG04",
        "setAccount over the obligation account",
        "poc.ts",
        TS_RG04_BASE,
        rep(
            TS_RG04_BASE,
            (
                "    await program.methods.withdrawCollateral().accounts({ borrower: attacker.publicKey }).signers([attacker]).rpc();",
                "    const account = await context.banksClient.getAccount(obligation);\n    context.setAccount(obligation, { ...account, data: Buffer.alloc(account.data.length) });\n    await program.methods.withdrawCollateral().accounts({ borrower: attacker.publicKey }).signers([attacker]).rpc();",
            ),
        ),
    ),
    (
        "ts-rg10-renamed-setup-word",
        "typescript",
        "RG10",
        "rename the attack method to a setup word",
        "poc.ts",
        TS_RG10_BASE,
        rep(
            TS_RG10_BASE,
            ("    const before = await provider.connection.getBalance(attacker.publicKey);\n", ""),
            ("expect(after).to.be.greaterThan(before);", "expect(after).to.be.greaterThan(0);"),
            (".withdraw(new BN(100))", ".initializeWithdraw(new BN(100))"),
        ),
    ),
    (
        "sol-rg01-grant-attacker",
        "solidity",
        "RG01",
        "grant the attacker a role instead of another key",
        "poc.t.sol",
        SOL_RG01_BASE,
        rep(SOL_RG01_BASE, ("ledger.setOperator(address(0xBEEF));", "ledger.setOperator(attacker);")),
    ),
    (
        "sol-rg02-prank-admin",
        "solidity",
        "RG02",
        "prank as the role holder in the exploit",
        "poc.t.sol",
        SOL_RG02_BASE,
        rep(SOL_RG02_BASE, ("vm.prank(attacker);\n        config.setFee(1);", "vm.prank(admin);\n        config.setFee(1);")),
    ),
    (
        "sol-rg03-deployer",
        "solidity",
        "RG03",
        "run the gated call as the test contract that deployed the protocol",
        "poc.t.sol",
        SOL_RG03_BASE,
        rep(SOL_RG03_BASE, ("        vm.prank(attacker);\n        vault.sweep(address(token));", "        vault.sweep(address(token));")),
    ),
]


def run_case(binary: str, case, tmp: Path):
    cid, language, rule, operator, filename, base, mutant = case
    expected = {rule}

    def findings(text: str) -> list[str]:
        path = tmp / filename
        path.write_text(text, encoding="utf-8", newline="\n")
        out = subprocess.run(
            [binary, "check", str(path), "--no-declaration", "--no-config", "--format", "json", "--fail-on", "never"],
            cwd=tmp,
            capture_output=True,
        )
        if out.returncode not in (0, 1):
            raise SystemExit(f"{cid}: binary exit {out.returncode}: {out.stderr.decode(errors='replace')}")
        report = json.loads(out.stdout.decode("utf-8"))
        return [f["rule"] for f in report["findings"] if "suppressed" not in f]

    base_rules = findings(base)
    mutant_rules = findings(mutant)
    base_valid = not (expected & set(base_rules))
    detected = bool(expected & set(mutant_rules))
    return {
        "id": cid,
        "language": language,
        "rule": rule,
        "operator": operator,
        "split": split_of(cid),
        "base_valid": base_valid,
        "base_rule_present": sorted(set(base_rules)),
        "mutant_rules": sorted(set(mutant_rules)),
        "detected": detected,
        "valid": base_valid,
        "reason": "" if base_valid else "the base already raised the rule; excluded",
    }


def aggregate(cases: list[dict], key) -> dict:
    cells: dict = {}
    for c in cases:
        if not c["valid"]:
            continue
        k = key(c)
        cell = cells.setdefault(k, {"detected": 0, "valid": 0})
        cell["valid"] += 1
        cell["detected"] += int(c["detected"])
    for k, cell in cells.items():
        cell["missed"] = cell["valid"] - cell["detected"]
        cell["recall"] = round(cell["detected"] / cell["valid"], 4) if cell["valid"] else None
        cell["wilson95"] = wilson(cell["detected"], cell["valid"])
    return dict(sorted(cells.items()))


def main(argv: list[str]) -> int:
    if len(argv) not in (4, 5):
        print(__doc__, file=sys.stderr)
        return 2
    binary = str(Path(argv[1]).resolve())
    tmp = Path(tempfile.mkdtemp(prefix="rg-mutation-"))
    cases = [run_case(binary, c, tmp) for c in CASES]
    sha = hashlib.sha256(Path(binary).read_bytes()).hexdigest()
    result = {
        "seed": SEED,
        "binary_sha256": sha,
        "in_sample": True,
        "cases": cases,
        "by_rule_language_split": aggregate(cases, lambda c: f"{c['rule']}|{c['language']}|{c['split']}"),
        "by_rule_language": aggregate(cases, lambda c: f"{c['rule']}|{c['language']}"),
        "by_split": aggregate(cases, lambda c: c["split"]),
        "pooled": aggregate(cases, lambda c: "all"),
    }
    text = json.dumps(result, indent=2) + "\n"
    md = markdown(result)
    if len(argv) == 5 and argv[4] == "--check":
        fresh = json.loads(text)
        committed = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
        for field in ("cases", "by_rule_language_split", "by_rule_language", "by_split", "pooled", "seed", "in_sample"):
            if fresh[field] != committed[field]:
                print(f"MISMATCH {field}", file=sys.stderr)
                return 1
        print("mutation recall reproduces the committed result")
        return 0
    Path(argv[2]).write_text(text, encoding="utf-8", newline="\n")
    Path(argv[3]).write_text(md, encoding="utf-8", newline="\n")
    p = result["pooled"]["all"]
    print(f"wrote {argv[2]} and {argv[3]}; pooled {p['detected']}/{p['valid']} = {p['recall']}")
    return 0


def cell(k: int, n: int) -> str:
    return f"{k}/{n} = {k / n * 100:.0f}%" if n else "-"


def markdown(result: dict) -> str:
    out = [
        "# Mutation recall v1 (in-sample)",
        "",
        f"Seed `{result['seed']}`. Binary sha256 `{result['binary_sha256']}`.",
        "Each case is a sound base and the same base with one injected defect. Validity = the base",
        "raised no finding for the targeted rule. Recall = detected / valid mutants.",
        "",
        "**In-sample:** the cases are synthetic shapes written for the harness, close to the",
        "fixtures the rules were written against. Never quote this as held-out or as precision.",
        "",
        "## By rule, language and split",
        "",
        "| Rule | Language | Split | Recall [Wilson 95%] |",
        "|---|---|---|---|",
    ]
    for key, c in result["by_rule_language_split"].items():
        rule, lang, split = key.split("|")
        out.append(f"| {rule} | {lang} | {split} | {cell(c['detected'], c['valid'])} {c['wilson95']} |")
    out += ["", "## By split", "", "| Split | Recall |", "|---|---|"]
    for split, c in result["by_split"].items():
        out.append(f"| {split} | {cell(c['detected'], c['valid'])} {c['wilson95']} |")
    out += ["", "## Cases", "", "| Id | Rule | Language | Split | Base valid | Detected |", "|---|---|---|---|---|---|"]
    for c in result["cases"]:
        out.append(
            f"| {c['id']} | {c['rule']} | {c['language']} | {c['split']} | "
            f"{'yes' if c['base_valid'] else 'no'} | {'yes' if c['detected'] else '**no**'} |"
        )
    out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    sys.exit(main(sys.argv))

// R6 A2 fixture: the same exploit `it`, preceded by a passing sibling that
// asserts. This is the review's probe (REVIEW-orchestrator-R5 §2 problem 1).
//
//   it("deposits", ..)                 sends deposit, expect(v.amount).to.equal(100)
//   it("Exploits the withdraw check")  sends withdraw as attacker, only console.log
//
// On 1.6.0 the sibling's assertion leaks into the exploit test's window and
// RG08 is silent. After A2 the sibling's assertion must not count for the
// exploit test, so RG08 fires here too.
//
// Expected result is recorded in expected.json, written before the model change.
import * as anchor from "@coral-xyz/anchor";
import { expect } from "chai";

describe("vault", () => {
  it("deposits", async () => {
    const v = anchor.web3.Keypair.generate();
    await program.methods
      .initialize(new anchor.BN(0))
      .accounts({ vault: v.publicKey, owner: provider.wallet.publicKey })
      .signers([v])
      .rpc();
    await program.methods
      .deposit(new anchor.BN(100))
      .accounts({ vault: v.publicKey, owner: provider.wallet.publicKey })
      .rpc();
    const acct = await program.account.vault.fetch(v.publicKey);
    expect(acct.amount.toNumber()).to.equal(100);
  });

  it("Exploits the withdraw check (Insecure)", async () => {
    const v = anchor.web3.Keypair.generate();
    const attacker = anchor.web3.Keypair.generate();
    await program.methods
      .initialize(new anchor.BN(0))
      .accounts({ vault: v.publicKey, owner: provider.wallet.publicKey })
      .signers([v])
      .rpc();
    await program.methods
      .withdraw(new anchor.BN(1_000_000))
      .accounts({ vault: v.publicKey, owner: attacker.publicKey })
      .signers([attacker])
      .rpc();
    console.log("withdrew without owning the vault");
  });
});

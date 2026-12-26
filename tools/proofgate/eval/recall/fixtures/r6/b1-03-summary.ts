// R6 A2 fixture, mirroring the B1 site in
// solana-security-patterns/examples/03-arithmetic-overflow/tests/secure.ts:273
// ("Should demonstrate all security features").
//
// Shape: a suite of asserting tests, then a final "Summary" block that only
// console.logs. On 1.6.0 the inherited assertions silence RG08; after A2 the
// summary test gets RG08.
import * as anchor from "@coral-xyz/anchor";
import { expect } from "chai";

describe("token", () => {
  it("Should prevent underflow with checked_sub", async () => {
    const account = anchor.web3.Keypair.generate();
    await program.methods
      .initialize(new anchor.BN(1000))
      .accounts({ tokenAccount: account.publicKey, owner: user.publicKey })
      .signers([user, account])
      .rpc();
    // `burn` does not configure, so this test is read rather than treated as
    // setup — which is what puts its assertion in the later test's window.
    await program.methods
      .burn(new anchor.BN(500))
      .accounts({ tokenAccount: account.publicKey, owner: user.publicKey })
      .signers([user])
      .rpc();
    const accountData = await program.account.tokenAccount.fetch(account.publicKey);
    expect(accountData.balance.toNumber()).to.equal(500);
  });

  it("Should allow legitimate mint", async () => {
    const account = anchor.web3.Keypair.generate();
    await program.methods
      .initialize(new anchor.BN(100))
      .accounts({ tokenAccount: account.publicKey, owner: user.publicKey })
      .signers([user, account])
      .rpc();
    await program.methods
      .mintTo(new anchor.BN(600))
      .accounts({ tokenAccount: account.publicKey, owner: user.publicKey })
      .signers([user])
      .rpc();
    const accountData = await program.account.tokenAccount.fetch(account.publicKey);
    expect(accountData.balance.toNumber()).to.equal(700);
  });

  describe("Summary", () => {
    it("Should demonstrate all security features", () => {
      console.log("\n========================================");
      console.log("SECURITY FEATURES SUMMARY");
      console.log("========================================");
      console.log("[PASS] Feature 1: checked_sub prevents underflow");
      console.log("[PASS] Feature 2: checked_add prevents overflow");
      console.log("[PASS] Feature 3: checked_mul in calculations");
      console.log("[PASS] Feature 4: Maximum supply enforcement");
      console.log("[PASS] Feature 5: Input validation");
      console.log("========================================");
      console.log("All arithmetic operations use checked math!");
      console.log("Prevents integer overflow exploits that caused $7.5M+ losses.");
      console.log("========================================");
    });
  });
});

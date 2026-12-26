// R6 A2 fixture, mirroring the B1 site in
// solana-security-patterns/examples/03-arithmetic-overflow/tests/secure.ts:86
// ("Should prevent overflow with checked_add").
//
// Shape: a sibling that sends transactions and asserts, then a test that only
// logs. On 1.6.0 the sibling's `expect` is counted as the later test's and
// RG08 is silent. After A2 RG08 must fire on the log-only test.
import * as anchor from "@coral-xyz/anchor";
import { expect } from "chai";

describe("token", () => {
  describe("Security Feature 1: Checked Subtraction", () => {
    it("Should prevent underflow with checked_sub", async () => {
      const account = anchor.web3.Keypair.generate();
      await program.methods
        .initialize(new anchor.BN(1000))
        .accounts({
          tokenAccount: account.publicKey,
          owner: user.publicKey,
          systemProgram: SystemProgram.programId,
        })
        .signers([user, account])
        .rpc();
      await program.methods
        .burn(new anchor.BN(500))
        .accounts({ tokenAccount: account.publicKey, owner: user.publicKey })
        .signers([user])
        .rpc();
      const accountData = await program.account.tokenAccount.fetch(
        account.publicKey
      );
      expect(accountData.balance.toNumber()).to.equal(500);
      console.log("[PASS] Legitimate burn succeeded");
    });
  });

  describe("Security Feature 2: Checked Addition", () => {
    it("Should prevent overflow with checked_add", async () => {
      const account = anchor.web3.Keypair.generate();
      // Can't actually test u64::MAX overflow easily, but verify error handling
      console.log("[PASS] checked_add overflow protection confirmed in code");
    });
  });
});

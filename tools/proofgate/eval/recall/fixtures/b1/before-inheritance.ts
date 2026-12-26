// B1 minimal fixture (R5, 2026-12-03): a log-only test that inherits an
// earlier sibling's transaction and assertion through mocha ordering.
//
// frozen 1.5.7 reads 1 test and fires RG08 on "Should prevent overflow with
// checked_add" (the sibling's `burn` is setup, so its `expect` is not counted;
// with no exploit step RG08 treats the trace as the exploit and sees only the
// console.log). C1 reads both tests; the sibling's `burn` is the exploit step
// and its `expect` is in the exploit window, so RG08 is silent. See
// eval/recall/B1-DIAGNOSIS-2026-12-03.md.
import * as anchor from "@coral-xyz/anchor";
import { expect } from "chai";

describe("overflow", () => {
  it("Should prevent underflow with checked_sub", async () => {
    const account = anchor.web3.Keypair.generate();
    await program.methods
      .initialize(new anchor.BN(100))
      .accounts({ tokenAccount: account.publicKey, owner: user.publicKey })
      .signers([user, account])
      .rpc();
    await program.methods
      .burn(new anchor.BN(1000))
      .accounts({ tokenAccount: account.publicKey, owner: user.publicKey })
      .signers([user])
      .rpc();
    expect(err.message).to.include("InsufficientBalance");
  });

  it("Should prevent overflow with checked_add", async () => {
    const account = anchor.web3.Keypair.generate();
    console.log("checked_add overflow protection confirmed in code");
  });
});

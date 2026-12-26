// R6 A2 fixture, mirroring the B1 site in
// solana-security-patterns/examples/05-account-closure/tests/secure.ts:145
// ("Should only allow closing to authority").
//
// Shape: an earlier sibling asserts, then this test wraps its work in
// try/catch where the `expect` is in the catch. Its own assertion only fires
// on the failure path, so on the happy path it asserts nothing; and on 1.6.0
// the sibling's assertion is inherited. After A2 RG08 must fire.
import * as anchor from "@coral-xyz/anchor";
import { expect } from "chai";

describe("account-closure", () => {
  it("Should allow closing own account", async () => {
    const account = anchor.web3.Keypair.generate();
    await program.methods
      .initialize()
      .accounts({ account: account.publicKey, owner: user.publicKey })
      .signers([user, account])
      .rpc();
    await program.methods
      .close()
      .accounts({ account: account.publicKey, owner: user.publicKey })
      .signers([user])
      .rpc();
    const closed = await program.account.vaultAccount.fetchNullable(
      account.publicKey
    );
    expect(closed).to.be.null;
  });

  it("Should only allow closing to authority", async () => {
    const account = anchor.web3.Keypair.generate();
    const attacker = anchor.web3.Keypair.generate();
    await program.methods
      .initialize()
      .accounts({ account: account.publicKey, owner: user.publicKey })
      .signers([user, account])
      .rpc();
    try {
      await program.methods
        .close()
        .accounts({ account: account.publicKey, owner: attacker.publicKey })
        .signers([attacker])
        .rpc();
      console.log("attacker closed someone else's account");
    } catch (err) {
      expect(err.message).to.include("Unauthorized");
    }
  });
});

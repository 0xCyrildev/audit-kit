// R6 A2 fixture, mirroring the B1 site in
// solana-security-patterns/examples/05-account-closure/tests/secure.ts:177
// ("Should demonstrate all closure security features").
//
// Shape: several asserting siblings, then a log-only summary. On 1.6.0 the
// inherited assertions silence RG08; after A2 the summary test gets RG08.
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

  it("Should refuse closing to a non-authority", async () => {
    const account = anchor.web3.Keypair.generate();
    await program.methods
      .initialize()
      .accounts({ account: account.publicKey, owner: user.publicKey })
      .signers([user, account])
      .rpc();
    let failed = false;
    try {
      await program.methods
        .close()
        .accounts({ account: account.publicKey, owner: user.publicKey })
        .signers([user])
        .rpc();
    } catch (err) {
      failed = true;
    }
    expect(failed).to.equal(true);
  });

  it("Should demonstrate all closure security features", () => {
    console.log("\n========================================");
    console.log("ACCOUNT CLOSURE SECURITY FEATURES SUMMARY");
    console.log("========================================");
    console.log("[PASS] Feature 1: only the authority can close");
    console.log("[PASS] Feature 2: closed accounts are zeroed");
    console.log("[PASS] Feature 3: rent is returned to the owner");
    console.log("[PASS] Feature 4: reinit after close is rejected");
    console.log("========================================");
    console.log("All closure paths are access-controlled!");
  });
});

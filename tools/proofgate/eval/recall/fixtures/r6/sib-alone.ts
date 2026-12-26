// R6 A2 fixture: the exploit test ALONE, with no earlier sibling.
//
// Rebuilt from the quote in the R5 review (§2 problem 1): the exploit `it`
// sends `withdraw` as an attacker and only `console.log`s, asserting nothing.
// Alone, RG08 must fire.
//
// Expected result is recorded in expected.json, written before the model change.
import * as anchor from "@coral-xyz/anchor";

describe("vault", () => {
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

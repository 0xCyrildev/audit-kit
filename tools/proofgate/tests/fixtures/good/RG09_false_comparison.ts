// RG09: a comparison that can fail is not a tautology. `1 != 0` and
// `1 != 1` are broken tests, not assertions that cannot fail.
import * as anchor from "@coral-xyz/anchor";
import { BN, Program } from "@coral-xyz/anchor";
import { Keypair } from "@solana/web3.js";
import { assert, expect } from "chai";

const AMOUNT = 100;

describe("vault", () => {
  const provider = anchor.AnchorProvider.env();
  const program = anchor.workspace.Vault as Program<any>;
  const attacker = Keypair.generate();

  it("checks a deliberate failure", async () => {
    const withdrawn = new BN(AMOUNT);
    await program.methods.withdraw(withdrawn).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();
    expect(1).to.equal(0);
    assert.equal(1, 0);
  });
});

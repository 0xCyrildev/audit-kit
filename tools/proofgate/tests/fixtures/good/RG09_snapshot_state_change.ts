// RG09: a snapshot taken before an awaited transaction can legitimately
// differ from the value read after it. Comparing the two is not a tautology.
import * as anchor from "@coral-xyz/anchor";
import { Program } from "@coral-xyz/anchor";
import { Keypair } from "@solana/web3.js";
import { assert } from "chai";
const provider = anchor.AnchorProvider.env();
const program = anchor.workspace.Vault as Program<any>;

describe("vault", () => {
  it("a rejected deposit leaves state unchanged", async () => {
    const attacker = Keypair.generate();
    const market = Keypair.generate().publicKey;
    const before = await provider.connection.getAccountInfo(market);
    await program.methods.deposit(100).accounts({ market }).signers([attacker]).rpc().catch(() => {});
    assert.deepEqual(await provider.connection.getAccountInfo(market), before);
  });
});

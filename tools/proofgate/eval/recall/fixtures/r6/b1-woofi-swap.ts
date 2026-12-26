// R6 A2 fixture, mirroring the B1 site in
// woofi-code/WOOFi_Solana/tests/1_woofi_swap.ts:354 ("swap_from_usdc_to_sol").
//
// Shape: an earlier swap test that asserts, then a swap test that only logs
// its balances. On 1.6.0 the earlier test's assertions are inherited and RG08
// is silent; after A2 RG08 must fire on the log-only swap.
import * as anchor from "@coral-xyz/anchor";
import { expect } from "chai";

describe("woofi-swap", () => {
  it("swap_from_sol_to_usdc", async () => {
    const fromAmount = 100_000;
    await program.methods
      .swap({
        fromAmount: new anchor.BN(fromAmount),
        minToAmount: new anchor.BN(0),
      })
      .accounts({
        payer: fromWallet.publicKey,
        woopoolFrom: solPoolParams.woopool,
        woopoolTo: usdcPoolParams.woopool,
        tokenOwnerAccountFrom: solTokenAccount,
        tokenOwnerAccountTo: usdcTokenAccount,
        rebateTo: fromWallet.publicKey,
      })
      .signers([fromWallet])
      .rpc();
    const toTokenAccountBalance = await provider.connection.getTokenAccountBalance(
      usdcTokenAccount
    );
    expect(Number(toTokenAccountBalance.value.amount)).to.be.greaterThan(0);
    console.log("toTokenAccount amount:" + toTokenAccountBalance.value.amount);
  });

  it("swap_from_usdc_to_sol", async () => {
    const fromAmount = 100_000; // USDC decimal is 6, means 0.1 USDC
    const solTokenAccount = payerSolTokenAccount;
    const usdcTokenAccount = payerUsdcTokenAccount;

    const initBalance = await provider.connection.getBalance(
      fromWallet.publicKey
    );
    console.log("fromWallet Balance:" + initBalance);
    const tokenBalance = await provider.connection.getTokenAccountBalance(
      usdcTokenAccount
    );
    console.log("USDC TokenAccount amount:" + tokenBalance.value.amount);
    console.log("USDC TokenAccount decimals:" + tokenBalance.value.decimals);

    await program.methods
      .swap({
        fromAmount: new anchor.BN(fromAmount),
        minToAmount: new anchor.BN(0),
      })
      .accounts({
        payer: fromWallet.publicKey,
        woopoolFrom: usdcPoolParams.woopool,
        woopoolTo: solPoolParams.woopool,
        tokenOwnerAccountFrom: usdcTokenAccount,
        tokenOwnerAccountTo: solTokenAccount,
        rebateTo: fromWallet.publicKey,
      })
      .signers([fromWallet])
      .rpc(confirmOptionsRetryTres);

    const finalBalance = await provider.connection.getBalance(
      fromWallet.publicKey
    );
    console.log("fromWallet Balance after:" + finalBalance);
  });
});

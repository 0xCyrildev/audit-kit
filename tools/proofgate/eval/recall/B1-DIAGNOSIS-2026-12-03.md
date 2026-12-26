# B1: diagnosis of the five lost RG08 findings (R5, 2026-12-03)

C1 (`r4/c1-setup-gate`, draft PR #83) changes `body_only_configures` so a test
is setup only when **every** instruction it sends
(`program.methods.<ix>(..)`) configures. It reads many more tests, and on the
708-file corpus it removed five RG08 findings (two in
`03-arithmetic-overflow/tests/secure.ts`, two in
`05-account-closure/tests/secure.ts`, one in `1_woofi_swap.ts:354`). R4-FINDINGS
labelled at least the first and last of these as true positives and said the
cause was not diagnosed. This file diagnoses them, with a minimal fixture and
the model each binary builds.

## The cause: mocha `before` inheritance, once the sibling is read

A TypeScript suite's earlier tests, `describe` bodies and `before`/`beforeEach`
hooks run before a given test; the trace includes them as that test's setup
(`crates/rg-model/src/solana/trace.rs`). RG08 (`no_assertion`,
`crates/rg-rules/src/solana/rules.rs`) counts an assertion only when it is in
the **exploit** phase:

```rust
for (i, _, c) in ctx.trace.calls() {
    if !ctx.is_exploit(i) { continue; }
    match c.class { CallClass::Assert => asserts += 1, ... }
}
if asserts > 0 { return; }   // RG08 stays silent
```

When the gate skips the earlier sibling as setup, its transactions land in the
**setup** phase, so their assertions are not counted and the gate's later test
looks assertion-free: RG08 fires. When C1 reads that sibling (its title or body
no longer marks it setup), the sibling's transaction becomes the **exploit**
step, its assertion is in the exploit window, and RG08 correctly stays silent.

So the five "lost true positives" are not RG08 losing a test it should flag:
they are tests whose frozen-build finding depended on the trace being truncated
at a setup boundary. Once the sibling is read, the inherited assertion is in
the exploit and the finding is (by RG08's own definition) a false positive.

## Minimal fixture (committed as `eval/recall/fixtures/b1/before-inheritance.ts`)

```ts
describe("overflow", () => {
  it("Should prevent underflow with checked_sub", async () => {
    const account = Keypair.generate();
    await program.methods.initialize(new anchor.BN(100)).accounts({...}).signers([user, account]).rpc();
    await program.methods.burn(new anchor.BN(1000)).accounts({...}).signers([user]).rpc();
    expect(err.message).to.include("InsufficientBalance");
  });

  it("Should prevent overflow with checked_add", async () => {
    const account = Keypair.generate();
    console.log("checked_add overflow protection confirmed in code");
  });
});
```

- **frozen 1.5.7**: `1 test`, RG08 on `Should prevent overflow with checked_add`
  ("prints 1 value(s) but asserts none"). The second test's trace is the first
  test's `initialize`+`burn` (setup) plus its own `console.log`; with no
  exploit step, RG08's fallback treats the trace as the exploit and the
  inherited assertion, still in setup, is not counted.
- **C1**: `2 tests`, no RG08. The first test is now read, its `burn` is the
  exploit step, and the inherited `expect(..)` is in the exploit, so RG08 is
  silent.

## The five, per file

| File | Finding (line) | Test | Own assertion? | In frozen it fires because | In C1 |
|---|---|---|---|---|---|
| `03-arithmetic-overflow/tests/secure.ts` | 86 | `Should prevent overflow with checked_add` | no (console.log only) | earlier `burn` is setup, its `expect` not counted | sibling read, `expect` in exploit → silent |
| same | 273 | `Should demonstrate all security features` | no (console.log only) | same | same |
| `05-account-closure/tests/secure.ts` | 145 | `Should only allow closing to authority` | see note | earlier sibling's `expect` in setup | sibling read → silent |
| same | 177 | `Should demonstrate all closure security features` | no | same | same |
| `woofi-code/.../1_woofi_swap.ts` | 354 | `swap_from_usdc_to_sol` | no (many console.log, no own assert) | earlier `#swap_between...` test's `expect` in setup | sibling read, eight inherited asserts in exploit → silent |

Note on the account-closure 145 test: it is under a `try/catch` whose `expect`
is in the catch; whether it "asserts" depends on the same window. In all five
the *only* assertion RG08 could rely on is inherited from a sibling, which is
exactly what the sibling being read changes.

## What this means for B2/B3

- C1 does not lose these as RG08 true positives in the R4 sense; it removes
  findings that depended on truncation. The label in R4-FINDINGS ("at least the
  first and last read as true positives") is too strong: the tests do not
  assert, but the sibling they inherit does, and C1 reads it.
- A C1 v2 must therefore be judged on the corpus delta with this cause in mind,
  and the recall side (RG08/RG09 ungated, A2) is the honest measure of what C1
  buys back. See `AMENDMENT-R5-C1-V2.md` (pre-registration) when the evaluation
  runs.
- The five findings are reproduced by the one fixture above; there is one cause,
  not five.

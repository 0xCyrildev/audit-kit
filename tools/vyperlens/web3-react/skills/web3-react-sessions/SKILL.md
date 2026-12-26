---
name: web3-react-sessions
description: Designs session keys and delegated, prompt-free execution for React dapps: scoped onchain session grants (expiry, per-token limits, fee caps), browser-held delegate keys and their custody, EIP-712 per-action intents, relayed/gasless submission, session status and revocation UX, wallet-path fallback, and wallet-granted permissions (ERC-7715/7710). Use when adding one-click trading, "enable trading", gasless or relayed actions, session keys, agent/API wallets, or any flow that should not open a wallet prompt per action.
---

# Web3 React Sessions

A session trades **one informed authorization** for **many prompt-free actions**. Three parties are involved and must stay distinct in code and in copy:

- **Owner** — the connected wallet. Signs once to grant a scope, and once to revoke it.
- **Delegate** — a key the app holds. Signs each action as a typed intent. It never holds funds.
- **Executor** — a relayer or bundler. Submits the intent, pays gas, and takes a bounded fee.

The security boundary is the **scope enforced onchain**, not where the browser keeps the key. Design every part of this feature assuming the delegate key will eventually leak, and ask what the thief can do with it.

Load `web3-react-transactions` first: the ordinary wallet path must be correct before a session path is added on top. Load `web3-react-transaction-engine` for the ordered steps and durable records, `web3-react-account-abstraction` when the wallet or a smart account enforces the scope, `web3-react-dapp-security` for the grant review, and `web3-react-ux` for the surrounding panels, buttons, and copy.

Copyable starters: [templates/session-policy.ts](templates/session-policy.ts) (pure status, fee-cap, limit, and execution-path logic) and [templates/session-vault.ts](templates/session-vault.ts) (at-rest protection for the delegate key). Provider and standards status changes quickly; read [the dated landscape notes](references/session-landscape.md) and then the current vendor docs before choosing an SDK.

## Decide Whether a Session Is Warranted

- One occasional action: use a normal transaction.
- Approve + action in one prompt: use an EIP-5792 batch (`web3-react-account-abstraction`).
- Repeated, latency-sensitive, bounded actions (trading, staking loops, claims, games), or gasless execution as a product requirement: a session earns its cost.

A session is an **optimization, never the only path**. Every action must stay executable as a plain wallet transaction, and the user must be able to turn sessions off globally and for a single action.

## Choose Where the Scope Is Enforced

| Model | Scope enforced by | Fits when |
| --- | --- | --- |
| Protocol session manager | Your audited contracts verify the owner's grant and the delegate's signature | Any wallet must work (EOA, Safe, hardware) and the protocol has session entrypoints. |
| Wallet-granted permission (ERC-7715 request, ERC-7710 redemption) | The wallet's delegation manager | The user's wallet supports it; discover at runtime, never by wallet brand. |
| Smart-account session validator (ERC-7579 / ERC-4337 modules, sub-accounts) | The account's validator module | The app provisions or controls the account (embedded or smart wallets). |
| Server-held signer with a policy engine | The provider's enclave and policies | Keys must not be in the browser; accept the provider as a trusted party. |

Rules that hold for every model:

- The frontend **consumes** an audited scope enforcer. It never substitutes for one with client-side checks.
- Never fake a session with a broad ERC-20 approval to an address whose key sits in the browser, and never ask a user to sign a raw EIP-7702 authorization to obtain one.
- Whatever enforces the scope, the app still owns status display, remaining limits, revocation, and the wallet-path fallback described below.

## Scope Design

A grant should bind: owner, delegate, chain and verifying contract, `validAfter`/`validUntil`, per-token spend limits, a call cap, a relayer fee cap, the allowed targets/actions, and a salt or id.

- **No arbitrary recipients.** Delegate-signed actions may only move funds between the owner's own balances and positions. Withdrawals to a new address always need the owner wallet.
- **Bounded by default.** Short expiry (hours to a week), limits pre-filled from the action the user is about to take, low fee cap. "Unlimited" is an explicit opt-in control (`∞`, encoded as max uint), carries a one-line consequence statement, and is never the silent default.
- **Policy clamps choice.** The effective value is `min(user choice, product policy)`; a user can tighten the scope, never loosen it. Validate the draft with a pure function.
- **Scope is immutable.** To change settings, revoke and create a new session; say so next to the settings.
- **Actions that outlive the session** (a resting limit order past `validUntil`) either get their expiry shortened with the user's consent or go through the wallet path. Tell the user which happened.
- Use basis points and `bigint`; parse percentages from strings without floating point.

## Status: The Chain Is the Authority

Derive status from a fresh onchain read of the session record, scoped by `{ owner, chainId, verifyingContract, sessionId }`. Local storage holds key material and a display cache; it is never proof that a session is live.

```ts
type SessionStatus =
  | 'active' | 'not-found' | 'wrong-owner' | 'revoked'
  | 'expired' | 'calls-exhausted' | 'not-yet-valid' | 'key-unavailable'
```

| Chain says | Local key | Result |
| --- | --- | --- |
| live | usable | Use the session. |
| live | missing, undecryptable, or for another delegate | `key-unavailable`: offer a new session **and** revocation of the orphan. Deleting a local key revokes nothing. |
| expired, revoked, exhausted | present | Wipe the sealed key; offer a new session. |
| not found | present | Wipe only when creation is no longer pending (a multisig may take hours; an RPC may lag). |
| owned by another account | any | Never use; never show under the connected account. |

- Re-derive status immediately before signing and after any awaited prompt, chain switch, or account change.
- Treat expiry with head-room: a session with less time left than an intent needs to be relayed and mined is already `expired`.
- Read remaining per-token allowance onchain. Deduct submitted-but-unconfirmed spends for display only, and reconcile on every confirmation.
- Sync tabs with a `storage` listener or `BroadcastChannel`; another tab may create, exhaust, or revoke the session.
- On disconnect or account switch, drop any unlocked secret from memory and re-scope all session state to the new identity.

## Delegate Key Custody

Generate a **fresh** key per session, per owner, per chain, per device. Never reuse a delegate address across sessions, never derive it from a wallet signature, and never transmit the secret anywhere.

Storage options, strongest first:

1. **Memory only.** Lost on reload. Right for high-value scopes.
2. **Non-extractable WebCrypto key.** Script can use it but cannot read it. WebCrypto offers P-256, not secp256k1, so the verifier needs P-256 support (a precompile or a WebAuthn-capable account).
3. **secp256k1 secret sealed at rest** under a non-extractable device key in IndexedDB, optionally wrapped again with a passphrase/PIN, with the owner, delegate, chain, and verifier bound as authenticated data. This is what `session-vault.ts` implements.
4. **Plaintext in `localStorage`/`sessionStorage`.** Never.

Be exact about what sealing buys. It protects copied storage, backups, and casual inspection. It does **not** stop script running in your origin — XSS, a compromised dependency, or a hostile extension can use the key exactly as your code does, and can unwrap the device layer and brute-force a short PIN offline. So: keep scopes small, ship a strict CSP, pin dependencies, and keep third-party scripts off signing routes.

Hygiene:

- Seal the key **before** requesting the grant, so a granted session can never lack a usable key; if the grant is rejected, discard the sealed record.
- Unseal only inside the signing call, zero the bytes afterwards, and keep the secret out of React state, logs, telemetry, URLs, and error reports.
- Feature-detect secure storage and say sessions are unavailable in this browser instead of degrading to plaintext.
- Serialize unlock prompts across tabs (Web Locks). A wrong-attempt counter is a UX control, not a security control; wipe the sealed key after a few failures and offer a new session.
- If a passphrase or PIN gates each action, say plainly that it is never stored and that losing it means creating a new session.

```ts
import { bytesToHex, hexToBytes } from 'viem'
import { generatePrivateKey, privateKeyToAccount } from 'viem/accounts'

const secret = Uint8Array.from(hexToBytes(generatePrivateKey()))
const delegate = privateKeyToAccount(bytesToHex(secret)).address
const binding = { app: 'acme-sessions', chainId, verifyingContract: sessionManager, owner, delegate }
const sealed = await vault.seal({ binding, secret, passphrase })
secret.fill(0)

// Later, per action: decrypt only for the duration of one signature.
const signature = await vault.use(sealed, { binding, passphrase }, (bytes) =>
  privateKeyToAccount(bytesToHex(bytes)).signTypedData({ domain, types, primaryType: 'SessionCall', message }),
)
```

## Creating a Session

1. **Draft.** Validate deadline, fee cap, and token limits against product policy.
2. **Key.** Generate and seal the delegate key.
3. **Grant.** The owner authorizes the scope through one of two transports:
   - a direct `createSession` transaction (simulate, send, wait for the receipt); or
   - an EIP-712 grant relayed for the user. Verify the signature locally with the public client's `verifyTypedData` (it covers ERC-1271 and counterfactual accounts) before sending it to the relayer.
4. **Confirm onchain.** The session is usable only once the session record is readable. Poll with a bound; do not enable the session path on a relayer acknowledgement or a hash.
5. **Persist** the sealed key and non-sensitive session metadata under the owner-and-chain scope.

The grant review must state, before the wallet prompt: the delegate address, the expiry as an absolute date, each token limit, the fee cap, what the key can do, and what it cannot do. Apply the approval and delegation rules in `web3-react-dapp-security`.

Contract-wallet owners need their own handling. Detect code at the owner address (an EIP-7702 delegated EOA, code prefix `0xef0100`, still signs like an EOA). A multisig grant may wait on co-signers, so persist the pending session id with its sealed key, show copy that names the cause ("confirm the transaction in your Safe"), and let the user resume later rather than failing on a short timeout.

**Create inline, not as a detour.** When the user presses the action without a live session, session creation appears as the first step of that action's stepper ("Create session key" → "Stake"), driven by the transaction engine. A dedicated create panel exists for users who want to tune settings first.

## Signing and Relaying an Intent

The delegate signs typed data that binds the session, the exact action, and the terms of execution. A representative shape — use the verifying contract's actual types:

```ts
const domain = { name: 'Acme SessionManager', version: '1', chainId, verifyingContract: sessionManager } as const
const types = {
  SessionCall: [
    { name: 'sessionId', type: 'bytes32' },
    { name: 'target', type: 'address' },
    { name: 'dataHash', type: 'bytes32' }, // hash of the typed action parameters
    { name: 'nonce', type: 'uint256' },
    { name: 'deadline', type: 'uint256' },
    { name: 'executor', type: 'address' },
    { name: 'feeAmount', type: 'uint256' },
  ],
} as const
```

- **Build the action locally** from the validated form: amounts, slippage bounds or minimum out, and the action's own deadline. Never sign a hash supplied by a server that the client cannot reconstruct.
- **Relayer responses are untrusted.** Schema-validate the fee quote and executor address; require the executor on a product allowlist and the fee at or under both the session cap and the amount shown to the user.
- **Short per-intent deadline** (minutes). Do not default it to the session expiry; a leaked signed intent should go stale quickly.
- **Nonces.** Unordered (bitmap) nonces allow parallel intents. Allocate locally, check against chain, coordinate across tabs, and on a stale-nonce error resync and retry once.
- **A relayer reply is a broadcast, not success.** Record `{ kind: 'relayed-intent', chainId, intentId, transactionHash? }` in the transaction engine, watch the receipt, then reconcile balances and remaining limits.
- **Label the signing phase truthfully.** The engine's wallet-prompt phase is local delegate signing here; show "Submitting…", never "Confirm in your wallet".
- **Map relayer error codes** to a small set of user-facing categories. Session-invalid codes re-derive status from chain and offer a new session. Re-creating a session is a new grant that needs the owner's signature: show it as a step, and retry automatically at most once.
- **Replace the missing speed bump.** With no wallet popup, offer a lightweight in-app confirmation for session actions that the user can switch off, and keep full review for high-impact actions.
- Use a separate EIP-712 domain for anything that is not execution (for example, authenticating a notifications channel), so those signatures can never be replayed as intents.

## Fees and the Fee Cap

- Show a "Session fee" row with the token amount, fiat value, and a tooltip explaining that it covers relayed, gasless execution. Keep the quote fresh.
- The cap is a fraction of the action's value, so small actions fail it. Compute the minimum amount with `bigint` (`minAmountForFeeCap`), mirroring the contract's rounding exactly.
- Below the minimum, block the session path with a message that offers both fixes: a clickable minimum that fills the input, and "turn off sessions" for this action.
- When sponsorship or the relayer is unavailable, say so and continue through the wallet: "Gasless transactions are turned off for this request. Confirm it in your wallet instead."

## One Decision Drives the UI

Compute the execution path with a pure function and render the primary button, the stepper, and the fee row from its result. Do not scatter session checks across components.

```ts
const path = selectExecutionPath({
  sessionsSupported, sessionsEnabled, status,
  amount, fee, maxFeeBps: Math.min(session.maxFeeBps, productMaxFeeBps),
  requiredAllowance, remainingAllowance, actionExpiresAt, sessionValidUntil,
})
// { path: 'session' }                              → "Stake" (no wallet prompt)
// { path: 'create-session', reason }               → steps: "Create session key" → "Stake"
// { path: 'wallet', reason }                       → ordinary approve/permit + transaction steps
// { path: 'blocked', reason: 'fee-exceeds-cap' }   → explain, offer minimum amount or wallet path
```

## Session Surface

- **Toggle and indicator.** A global "Use sessions" switch, remembered per account, and a header indicator that distinguishes *available* from *active*.
- **Create panel.** Explanation first (what a session is and the three ways it ends: expiry, revocation, exhausted limits), then a settings card: deadline, max fee percentage, token limits. Each field has a tooltip. The primary button sits at the bottom and shows its pending label.
- **Manage panel.** The current session and any others for this account on the selected chain (other devices included), each with id, remaining token limits, fee cap, expiry countdown, and a Revoke button. An empty state names the chain.
- **Revocation** is an owner transaction with pending and confirmed states; wipe the sealed key only after it confirms.
- **Active-session notice** in the action panel: no wallet approval will be requested, with a link to the explanation.
- **Terminal states** get one specific sentence and one next step each: expired, revoked, limit reached, not active yet, belongs to another wallet, no longer valid.

Do not report the delegate address, session id, or remaining limits as analytics identity. Record funnel milestones only: session offered, created, used, fell back to wallet, revoked.

## Tests

- **Pure:** draft validation and policy clamping; every `SessionStatus` branch and its precedence; fee-cap minimum at rounding edges; unlimited detection; every execution-path branch.
- **Vault:** round trip, wrong passphrase, binding mismatch, missing device key, tampered record, zeroing after success and after a thrown error.
- **Integration:** rejected grant leaves no usable key; pending multisig grant resumes; stale nonce resync; relayer outage and sponsorship-off fall back to the wallet path; second tab revokes.
- **Fork/Anvil:** the delegate cannot exceed a token limit, cannot act after expiry or revocation, cannot be charged above the fee cap, and cannot move funds to a foreign recipient. Assert that revocation and expiry are reflected in the UI from chain state alone.

## Checklist

- [ ] Wallet path works with sessions off; sessions can be disabled globally and per action.
- [ ] Scope has expiry, per-token limits, fee cap, allowed actions, and no arbitrary recipient.
- [ ] Unlimited limits are an explicit, explained opt-in; defaults are bounded.
- [ ] Status comes from chain state and is re-derived before each signature.
- [ ] Delegate key is fresh, sealed before the grant, never plaintext at rest, never sent or logged.
- [ ] Grant review shows delegate, absolute expiry, limits, fee cap, can/cannot.
- [ ] Intents bind chain, verifying contract, session, action hash, nonce, short deadline, executor, and fee.
- [ ] Relayer quote, executor, and errors are validated; a relayer reply is not treated as success.
- [ ] Remaining limits, expiry countdown, and one-click revoke are visible; orphaned sessions can be revoked.
- [ ] Fee-cap, expiry, exhaustion, and relayer-outage branches each have copy and a next step.

## Source-Derived Patterns

Generalized from the Flying Tulip web app as shipped on 2026-12-07; evidence, exact copy, and the points where this skill deliberately differs are in [Flying Tulip Research Notes](../../references/flying-tulip-patterns.md).

- Protocol `SessionManager` with `createSession` / `revokeSession` / per-session `tokenAllowance`, and a `SessionCall` typed intent binding session, target, action hash, nonce, deadline, executor, and fee.
- Delegate key generated in the browser and sealed under a non-extractable IndexedDB device key plus a PIN-derived key, with owner and delegate as authenticated data.
- Session creation offered both as a relayed EIP-712 grant and as a direct transaction, with onchain polling before use and extended waits for contract wallets.
- One executor that selects session, inline session creation, or the direct wallet path, with a fee-cap minimum amount and a per-action "turn off sessions" escape.
- Session status validated from onchain fields with distinct copy per terminal condition, and cross-tab synchronization of session state.

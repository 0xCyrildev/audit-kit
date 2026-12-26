# Flying Tulip Research Notes

**Product examined:** the Flying Tulip web app, starting from `https://flyingtulip.com/ftusd/stake/?chainId=146` (Sonic), footer version `0.3.8`
**Date:** 2026-12-07
**Scope:** the Session (session key) feature and the general UI/UX of the action screens.

This is source material for `web3-react-sessions` and `web3-react-ux`. It records design lessons from a third-party product at one point in time. It is not an audit, the contracts were not reviewed, and nothing here is a mandate to copy the design.

## How It Was Examined

- Read-only `GET` requests for the page HTML, 143 JavaScript chunks, and the English message catalog (`/messages/en-*.json`, about 4,100 strings).
- A headless browser for screenshots, rendered text, and the accessibility tree at 1440 px and 390 px.
- The public docs (`docs.flyingtulip.com`, chiefly `/guides/relayers-and-session-keys/`).
- No wallet was connected and nothing was signed or posted. Wallet-gated states are reconstructed from code and copy, and are marked as inferred where that matters.
- The code is minified. Identifiers, ABI fragments, typed-data definitions, storage keys, constants, and quoted copy below were checked by text search against the downloaded files. Control flow was read once from minified source and may be imprecise.

**Observed stack:** Next.js (App Router, static export), Tailwind v4 design tokens, Radix primitives, Vaul drawers, ConnectKit, Wagmi 2.19 with Viem 2.x, TanStack Query, Jotai, Recharts, NumberFlow, a custom toast system, and a single ICU message catalog (next-intl style keys).

## Session Architecture

Flying Tulip implements sessions at the **protocol level**: a `SessionManager` contract plus a relayer. It does not depend on EIP-5792, ERC-4337, or wallet-granted permissions, so it works with any wallet that can send one transaction or sign one typed message.

### Contract surface (from the shipped ABI)

```text
createSession(address delegate, uint48 validAfter, uint48 validUntil, uint32 maxCalls,
              uint16 maxFeeBps, (address token, uint256 limit)[] limits, bytes32 salt)
    returns (bytes32 sessionId)
revokeSession(bytes32 sessionId)
sessions(bytes32) view returns (owner, delegate, validAfter, validUntil, maxCalls, maxFeeBps)
revoked(bytes32) view returns (bool)
tokenAllowance(bytes32 sessionId, address token) view returns (uint256)
nonceBitmapWord(bytes32, uint248) / isNonceUsed(bytes32, uint256)
```

The same manager address is configured for every product area (ftUSD, lend, trade, swap) on a chain. The client computes the session id from owner, delegate, and a salt.

### Typed data

- Domain: `{ name: "FT SessionManager", version: "1", chainId, verifyingContract }`.
- Grant, signed by the owner for relayed creation: `Session { owner, delegate, validAfter, validUntil, maxCalls, maxFeeBps, AssetLimit[] limits, salt }`.
- Per-action intent, signed by the delegate: `SessionCall { sessionId, target, dataHash, nonce, deadline, executor, feeAmount }`.
- `dataHash` commits to a typed action, for example `SessionMint(address collateralToken,uint256 collateralAmount,bytes32 ref,uint256 txDeadline,uint256 minFtUSDOut)`; there are equivalents for redeem, deposit, withdraw, claim, borrow, and repay.
- Non-execution signatures use a different domain (`"FT Notifications"`), so they cannot be replayed as intents.

**Lesson:** the intent binds the session, the exact action including slippage bounds, a nonce, a deadline, the specific executor, and the fee. Nothing the relayer can change is left unsigned.

### Delegate key custody

- A fresh EOA key is generated in the browser for each session.
- It is encrypted twice with AES-GCM: an inner layer under a key derived from a 6-digit PIN (PBKDF2-SHA-256, 310,000 iterations, random salt) and an outer layer under a **non-extractable** per-owner AES-256 `CryptoKey` stored in IndexedDB (`ft-session-vault` / `device-keys`).
- Both layers authenticate `ft-session-delegate-key/v1|{owner}|{delegate}` as additional data.
- Only the ciphertext record is kept in `localStorage`, alongside non-sensitive session metadata and a display cache of limits and expiry.
- Decrypted bytes are zeroed after use. PIN prompts are serialized across tabs with `navigator.locks`. Weak PINs are rejected, and the sealed key is wiped after three wrong attempts.
- A cleanup routine removes legacy plaintext keys. Without IndexedDB or SubtleCrypto the app refuses: "Secure key storage is unavailable in this browser, so a session cannot be created".

### Creation

1. The client asks the backend whether relayed creation is available and receives a policy (`validitySeconds`, `maxFeeBps`, `maxCalls`).
2. **Relayed path:** the owner signs the `Session` typed data; the client verifies the signature, posts it, and polls `sessions(id)` until it exists. The effective fee cap is `min(user, policy)`.
3. **Wallet path:** the owner sends `createSession` directly.
4. For contract wallets (code present and not an EIP-7702 `0xef0100` delegation) the wait is extended to ten minutes, with the message "Session creation timed out. If your Safe requires multiple signatures, please confirm the transaction in your Safe and try again."

When an action is pressed without a usable session, creation runs inline as a step labelled "Create Session Key".

### Execution

1. Fetch a relayer fee quote for the intent type.
2. If there is no session, it is expired, or `tokenAllowance` is insufficient, create one inline.
3. Permit or approve the token if needed.
4. Fetch the relayer's sender address, which becomes the signed `executor`.
5. Pick a nonce from a local counter checked against the onchain bitmap.
6. Unlock the key with the PIN, sign `SessionCall`, and post it; the reply carries a transaction hash.

Relayer failures arrive as codes mapped through one catalog section (about ninety codes). Session-invalid codes share a single message; a stale nonce is resynced and retried automatically.

### Fee cap

The "Max fee percentage" setting becomes `maxFeeBps`. The client computes the minimum action amount for which the relayer fee fits under the cap and blocks the session path below it, with copy that offers both fixes:

> Session fee is greater than {percentage}% of your Stake amount. The minimum Stake amount is <clickAmount>{amount} {symbol}</clickAmount>. <turnOff>Turn off</turnOff> sessions to Stake.

When sponsorship is unavailable: "Gasless transactions are turned off for this request. Confirm it in your wallet instead."

### Status and limits

- Validity is derived from `sessions()`, `revoked()`, the time bounds, and the owner; conditions are `notFound`, `expired`, `notYetValid`, `callsExceeded`, `revoked`, `notOwner`, each with its own sentence ("Your session has expired. Create a new session key to continue.").
- Remaining limits are read from chain and decremented locally after a spend; limits at or above `2**128` are treated as unlimited and shown as `∞`.
- Other tabs are kept in step through a `storage` listener.
- Orders that would outlive the session are handled explicitly: "Sessions is unavailable because your order can outlive this session. Adjust your expiration date to {duration} if you want to use sessions." and "Session expires before limit order expiration date. Limit order is submitted on-chain instead."

### Session UI and copy

- **Create panel:** title "Create Session"; heading "How Does Session Work?"; the explanation "A session is an on-chain authorization that binds a delegate key to a specific scope. Users create a session once, and the session key can then sign per-action intents until the session expires, is revoked, or its limits are exhausted."; a "Session Settings" card with "Session deadline" (default 1 week), "Max fee percentage" (default 5), and "Token Limits" with an "Add token" picker and per-token rows carrying an `∞` toggle; each field has a tooltip; a pinned "Create Session" button that becomes "Creating Session...".
- **Header and wallet panel:** "Use sessions", "Session available", "Active session"; "No Active Sessions" / "{count} Active Sessions"; "Current Session" and "Other Sessions" cards with ID, Token Limits, Max Fee Percentage, Expiry, and Revoke.
- **Action panel:** "With active Session you do not need to approve transactions in your wallet to submit them on-chain. Learn more about Sessions."; a "Session fee" row with "The Session fee is charged to cover gasless smart contract interactions."
- **PIN:** "Choose a 6-digit PIN. You have to enter it to approve each Session's action. Your PIN is never stored."; "PIN is not stored, you have to create a new Session if PIN is lost."; "Incorrect PIN, {count} attempts remaining."
- **Settings:** "Current Session — Disable current Session to update session parameters."; "Enable Session confirmation" and "Don't show Session confirmations again."

## General UX Observations

### Navigation and state

- Products, ecosystem, and resources open as mega-menus with a one-line description per item.
- Each action is its own route (`/ftusd/buy/`, `/ftusd/stake/`, `/ftusd/unstake/`); the chain is a query parameter, and one leveraged product keeps its whole form in the URL (`?chainId=146&exposureToken=wS&collateralToken=ftUSD&leverage=1.1`).
- `?chainId=` works without a wallet and changes the data shown.
- Documented deep-link parameters (`?token=&amount=<n|max>`) "are consumed on load and cleared from the URL. If the user's wallet is not connected, params are stored and re-applied after wallet connect."
- A disconnected visitor sees stats, charts, dashboards, markets, and prices. Inputs are disabled and the primary button reads "Connect Wallet".

### Forms and review

- Two stacked panels ("You stake" / "You receive") with a token chip carrying a network badge, a wallet balance, a large amount, and a fiat line.
- Shortcuts "Max", "75%", "50%", "25%"; states "Enter Amount" and "Insufficient funds".
- Limits and minimums inside sentences are controls that fill the input (`<clickLimit>`, `<applyMax>`, `<clickAmount>`).
- Capacity is stated before commitment: "Mint will be processed immediately" versus "Mint will be queued", with "Settlement: ~{delay}".
- The review drawer shows "Step {step} of {totalSteps}", names each step ("Approve to use your {symbol}" / "Permit to use your {symbol}" → the action), and says "Perform actions in your wallet". Fee rows carry explanations.
- Retry is step-aware: "Your {symbol} swap landed. Retry only runs the deposit; it never swaps again." Moving inputs are announced: "Your maximum amount updated to {max} {symbol}."

### Feedback and data

- Four transaction states, each with a title and one sentence, plus "View in Explorer" and "Re-submit".
- Toasts stack with "Close all" and "Mark as read"; notifications can be disabled while errors still show; toasts use `status`/`alert` live regions.
- Compact figures expose the exact value and a definition on hover (`$881.57K` → "881,568.901586 ftUSD — ftUSD value of capital locked in the protocol.").
- APY breakdown rows are captioned with their formula and their data source.
- Stale and failed data are labelled: "Delayed", "Updating…", "Chart unavailable. Switch markets or refresh to retry."
- Empty states lead somewhere: "You haven't made any transactions" with a "Buy & Stake ftUSD" action.

### Surfaces and system

- "How does X work?" opens a drawer on desktop and a draggable bottom sheet on mobile: summary, info callout, flow diagram, pinned "Learn more".
- Global settings hold language, currency, theme, and an animations toggle.
- True-black background, two surface levels, a single violet accent, a 4–24 px radius scale, a sans UI face with a serif display face.
- On mobile, the trade chart collapses to a sparkline card with "Full Chart →".
- Footer links to risk, security, and audit docs and shows the app version.

## Where the Skills Deliberately Differ

These are the points where the generalized guidance asks for something other than what was observed.

| Observed | Guidance in the skills | Why |
| --- | --- | --- |
| Token limits default to `∞` | Bounded defaults; unlimited is an explained opt-in | The limit is the main thing standing between a leaked key and the user's balance. |
| Each intent's `deadline` is the session's `validUntil` | Short per-intent deadline | A signed intent that leaks or is held back should expire in minutes. |
| 6-digit PIN as the inner encryption layer | Describe it as a presence check, not as strong encryption | A six-digit space is searchable offline once the outer layer has been unwrapped inside the origin. |
| PBKDF2 at 310,000 iterations | 600,000 in the template, stored per record | Current guidance for PBKDF2-SHA-256 is higher; storing the count lets it rise. |
| Percentage converted through floating point | Parse the string to basis points | Token and fee math stays out of `number`. |
| No `prefers-reduced-motion` rules in CSS; an in-app toggle only | Honor both | A system preference should work without finding a setting. |
| Info and toggle icon buttons without accessible names | Name every icon button | They are announced as "button". |
| A "Network switched" toast on load for a disconnected visitor | No unsolicited chain switches or toasts | The visitor did nothing. |
| Inputs disabled while disconnected | Prefer keeping inputs usable and preserving them through connect | Lets a visitor see a quote before committing to connect. |

## What Could Not Be Determined

- The contract source and how the manager enforces limits, the fee cap, and the call cap (enforcement is inferred from the ABI and client checks).
- Whether a delegate-signed action can ever direct funds to an address other than the owner; the public docs do not say.
- The relayer's eligibility rules and the full request and response bodies.
- Any behavior that requires a connected wallet: live button transitions, toasts during a real transaction, and post-confirmation refresh.

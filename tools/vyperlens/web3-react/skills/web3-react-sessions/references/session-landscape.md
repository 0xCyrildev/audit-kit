# Session Keys: Standards and Provider Landscape

**Checked:** 2026-12-07, against the live pages linked below.

This area changes faster than any other part of the stack. Treat this file as a map of where to look, not as an API reference: before writing code, open the linked page and write to the installed SDK version. Entries marked *unverified* were not confirmed from a live page on the date above.

## Standards

| Standard | What it gives a session design | Status and notes |
| --- | --- | --- |
| [ERC-7715](https://eips.ethereum.org/EIPS/eip-7715) | The app asks the wallet to grant an execution permission to an app-held session account. Current methods: `wallet_requestExecutionPermissions`, `wallet_revokeExecutionPermission`, `wallet_getSupportedExecutionPermissions`, `wallet_getGrantedExecutionPermissions`. | Draft. The spec no longer defines `wallet_grantPermissions`; older SDK actions still use that name and schema. |
| [ERC-7710](https://eips.ethereum.org/EIPS/eip-7710) | Redemption of a delegation through a delegation manager (`redeemDelegations`). | Draft. Pairs with ERC-7715. |
| [EIP-5792](https://eips.ethereum.org/EIPS/eip-5792) | `wallet_sendCalls`, `wallet_getCallsStatus`, `wallet_getCapabilities`. Batching and capability discovery, not sessions by itself. | See `web3-react-account-abstraction`. |
| [EIP-7702](https://eips.ethereum.org/EIPS/eip-7702) | Lets an EOA run account code, including a session-key validator. | Final. Wallets are told not to expose arbitrary authorization signing; a dapp must not ask for it. |
| ERC-7579 Smart Sessions | An account module validates session-key signatures against target, selector, parameter, time, and usage rules. | See the [Rhinestone overview](https://docs.rhinestone.dev/smart-wallet/smart-sessions/overview). |
| [ERC-7739](https://eips.ethereum.org/EIPS/eip-7739) | Nested typed-data hashing so one owner's ERC-1271 signature cannot be replayed across that owner's smart accounts. | Draft. Relevant whenever a contract wallet signs a session grant. |
| [EIP-7951](https://eips.ethereum.org/EIPS/eip-7951) | P-256 signature verification precompile (successor to RIP-7212). | Final. This is what makes non-extractable WebCrypto session keys verifiable onchain. |

## Libraries and Providers

| Provider | Entry points as documented | Key held by | Scope enforced by |
| --- | --- | --- | --- |
| Viem | [`sendCalls`](https://viem.sh/docs/actions/wallet/sendCalls); [`erc7715Actions().grantPermissions`](https://viem.sh/experimental/erc7715/grantPermissions) under `viem/experimental` | — | — |
| Wagmi | [`useSendCalls`](https://wagmi.sh/react/api/hooks/useSendCalls), [`useCapabilities`](https://wagmi.sh/react/api/hooks/useCapabilities), `useCallsStatus` in the main export | — | — |
| MetaMask Smart Accounts Kit | [`requestExecutionPermissions`, then `sendTransactionWithDelegation` / `sendUserOperationWithDelegation`](https://docs.metamask.com/smart-accounts-kit/guides/advanced-permissions/execute-on-metamask-users-behalf/) | App session account | Delegation manager and caveats |
| Rhinestone | [`definePermissions`, `grantPermissions`, `sendIntent`, `revokeSessionGrant`](https://docs.rhinestone.dev/wallets/session-keys/create-a-session.md) | App | ERC-7579 validator |
| ZeroDev | [`toPermissionValidator` with signers and call, gas, rate-limit, and timestamp policies](https://docs.zerodev.app/sdk/permissions/intro) | App | Kernel permission validator |
| Alchemy | [`wallet_createSession`, then `wallet_prepareCalls` / `wallet_sendPreparedCalls`](https://www.alchemy.com/docs/wallets/reference/wallet-apis-session-keys/api.md) | App | Modular account or EIP-7702 account |
| Base Account | [`requestSpendPermission`](https://docs.cdp.coinbase.com/coinbase-wallet/reference/spend-permission-utilities/requestSpendPermission.md); [Sub Accounts](https://docs.cdp.coinbase.com/coinbase-wallet/improve-ux/sub-accounts.md) | Spender, or a non-extractable browser key for a sub-account | Spend permission manager |
| Abstract Global Wallet | [`useCreateSession`](https://docs.abs.xyz/abstract-global-wallet/agw-react/hooks/useCreateSession.md) with call and transfer policies, `feeLimit`, `expiresAt` | App | Onchain validator plus a [policy registry](https://docs.abs.xyz/abstract-global-wallet/session-keys/overview.md) |
| Privy | [`useSigners().addSigners`](https://docs.privy.io/wallets/using-wallets/signers/add-signers) | Provider enclave | Provider policy engine |

Notes from this check:

- Viem's ERC-7715 action is marked experimental and uses the earlier schema (`expiry`, `signer`, `permissions[].policies`). For a wallet that implements the current draft, use that wallet's kit.
- No permissions hook was listed in Wagmi's documentation; build session hooks on your own query and mutation layer.
- Porto (Ithaca) was archived on GitHub on 2026-08-19. Check a provider's maintenance status before depending on it for custody of user authority.
- Per-wallet support for EIP-5792 and EIP-7702 was not surveyed. Detect it at runtime.
- Biconomy, Dynamic, and Turnkey session features were *unverified*.

## Protocol-Level Session Designs

Each of these lets an owner authorize an app-held key once; they differ in what the key may do and how it ends.

| Product | Grant | Bounds | Withdrawals by the session key | Source |
| --- | --- | --- | --- | --- |
| Flying Tulip | `createSession` transaction or relayed EIP-712 grant | Expiry, per-token limits, fee cap, call cap | Not documented | [Research notes](../../../references/flying-tulip-patterns.md) |
| Hyperliquid | `approveAgent` signed by the master account | Named agents with `valid_until`, up to 180 days | *Unverified* | [Docs](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/nonces-and-api-wallets) |
| GMX | Owner-signed subaccount approval, relayed | Expiry, action count | *Unverified* | [Docs](https://gmx-docs.pages.dev/docs/api/contracts/delegated-trading/) |
| Polymarket | EIP-712 batch calling `authorizeSessionSigner` | Fixed validity, product scope | No; revoking cancels open orders | [Docs](https://docs.polymarket.com/trading/session-keys.md) |
| Orderly | EIP-712 `AddOrderlyKey` (ed25519 key) | Scope string, expiry up to 365 days | No; needs a wallet signature | [Docs](https://orderly.network/docs/build-on-omnichain/user-flows/wallet-authentication) |
| Derive | Scoped session keys; a child's scope must be a subset of its parent's | Expiry, subaccounts, IP allowlist | Grantable as a scope | [Docs](https://docs.derive.xyz/authentication/session-keys.md) |
| dYdX v4 | Composable authenticators (`AllOf` / `AnyOf` of signature, message, subaccount, and market filters) | Message types, markets | Can be excluded | [Docs](https://docs.dydx.xyz/concepts/trading/authenticators) |

Lessons that recur across them:

- **Never reuse a delegate address.** Hyperliquid documents that once an agent is pruned, its old signed actions can become replayable.
- **A session is usable only after the system of record lists it.** Polymarket's guidance is to wait until the key appears in the signer list.
- **Withdrawal stays with the owner** in most designs. Where it can be granted, it is a distinct, explicit scope.
- **Defaults vary from a week to a year.** Pick the shortest that fits the product; a long default is a product decision that needs a stated reason.

## Incidents to Design Against

- **Malicious EIP-7702 delegations.** Early delegation activity was dominated by sweeper contracts that drain any EOA that authorizes them ([The Block](https://www.theblock.co/post/356481)). A dapp never asks for a raw authorization, and treats delegation targets as an allowlist.
- **Front-end compromise defeats signer intent.** In the February 2025 Bybit theft, injected JavaScript in a signing UI led signers to approve a `DELEGATECALL` they did not intend ([NCC Group analysis](https://www.nccgroup.com/research/in-depth-technical-analysis-of-the-bybit-hack/)). Any key the page holds is exposed to the same class of attack; scope is the mitigation that still holds.
- **Cross-account signature replay** for contract wallets, addressed by ERC-7739.
- **Schema drift between specs and SDKs.** Field names, method names, and units (seconds versus milliseconds for expiry) have changed between drafts. Validate what you send and what comes back.

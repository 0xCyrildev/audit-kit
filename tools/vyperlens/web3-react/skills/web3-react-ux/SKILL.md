---
name: web3-react-ux
description: Shapes the product UX of EVM React dapps: usable-before-connect screens, URL and deep-link state, the primary action button state machine, amount inputs, number and limit formatting, in-place explanations and "how it works" panels, review steppers, transaction feedback and toasts, stale/empty/error states, drawers and mobile sheets, preferences, and accessibility. Use when designing or reviewing dapp screens, forms, action panels, onboarding, copy, or anything about how a Web3 flow feels to use.
---

# Web3 React Product UX

A dapp screen has four jobs: show **what I can do**, **what will happen if I do it**, **what is stopping me right now**, and **what happened after**. Most Web3 UX failures are one of those four left unanswered — a disabled button with no reason, a number with no definition, a spinner with no end state.

This skill covers the presentation layer. Correctness lives elsewhere: `web3-react-transactions` for execution states, `web3-react-transaction-engine` for durable multi-step flows, `web3-react-onchain-data` for freshness, `web3-react-dapp-security` for warnings and review content, `web3-react-sessions` for prompt-free execution. Nothing here relaxes a rule in those skills; good UX states the truth more clearly, it does not hide steps.

## Work Before the Wallet

- Render the real product for a disconnected visitor from app-owned public reads: stats, prices, rates, charts, and the complete action form.
- The primary button becomes "Connect Wallet". Nothing else needs a modal or a gate.
- Whatever the visitor typed or selected survives connecting. Never reset the form on account change unless the value is account-specific.
- Do not prompt for a chain switch, and do not toast one, because a page loaded. A chain switch is requested once, at the moment an action needs it.

## Put Shareable State in the URL

- Encode the **feature's target chain** (`?chainId=146`), the active tab or action (a route per action is better than hidden tab state), and selected markets or tokens. A link should reproduce the screen.
- The URL chain selects what the page reads and displays. It is not the wallet's chain and must not trigger a switch on load.
- Support one-shot prefill parameters (`?token=…&amount=…`, `amount=max`): apply once, then remove them from the URL so a refresh does not re-apply. If the wallet is not connected yet, hold them and apply after connect.
- URL parameters are untrusted input. Validate chain and token against the product registry, parse amounts with the token's decimals, never prefill a recipient without the usual friction, and never submit anything from a link.
- Give long pages copyable section anchors.

## One Primary Button, One Blocking Reason

Derive the primary button from a single pure function with a fixed precedence. The label names the one thing that is blocking; when nothing blocks, it names the action.

| Order | Condition | Label (example) | Enabled |
| --- | --- | --- | --- |
| 1 | Disconnected | Connect Wallet | yes |
| 2 | Feature unavailable on this chain | Switch to Sonic | yes |
| 3 | Required data loading or unavailable | Loading… / Retry | no / yes |
| 4 | No amount | Enter Amount | no |
| 5 | Amount exceeds balance | Insufficient USDC | no |
| 6 | Below minimum, above limit or capacity | Reduce amount / Minimum 5 USDC | no |
| 7 | Ready | Review Stake / Stake 100 USDC | yes |
| 8 | In flight | Confirm in wallet… / Staking… | no |

```ts
type PrimaryAction =
  | { kind: 'connect' }
  | { kind: 'switch-chain'; chainId: number }
  | { kind: 'blocked'; reason: 'loading' | 'no-amount' | 'insufficient-balance' | 'below-minimum' | 'above-limit' }
  | { kind: 'ready'; path: 'session' | 'wallet'; steps: readonly string[] }
  | { kind: 'pending'; phase: 'awaiting-wallet' | 'confirming' }
```

- A disabled button always explains itself, in its label or in one line directly above it. Never show a bare "Confirm" or a silent grey button.
- Compute it from validated form state, balances, allowances, capability, and the execution path — the same inputs the submit handler rechecks.
- Unit-test the precedence. This function is the most-read line of copy in the product.

## Amount Inputs

- Keep the field as a string; convert with `parseUnits` at the validated boundary and never through a JS `number`.
- Limit decimals to the token's precision as the user types, accept the locale's decimal separator, and reject scientific notation.
- Show the balance beside the field ("Wallet: 12.50") and make it clickable. Offer Max and percentage shortcuts; Max on a native token reserves gas.
- Show the fiat value under the amount, and label a missing price as unavailable rather than `$0.00`.
- Pair "You pay" with "You receive" and update the second from a fresh quote or rate; mark it as an estimate when it is one.
- **Make corrections clickable.** When copy mentions a limit, a minimum, or a maximum, the number is a control that fills the input: "The minimum amount is **5 USDC**", "You can close at most **1.2 ETH**".

## Numbers People Can Trust

- Compact in the layout, exact on demand: `$881.57K` with a tooltip showing `881,568.901586 ftUSD` and a one-sentence definition.
- Never round a balance or a received amount up. Show very small values as `<0.01`, not `0`.
- Render unlimited allowances and limits as `∞`, never as a 78-digit integer or a truncated one.
- Every rate carries its window and basis ("APY, last 30 days"). Where a yield is composed, show the formula and the data source next to it. Projections say they are not guaranteed.
- Use tabular numerals for columns and changing values. Animated number transitions respect reduced motion.
- A change badge states its period. A cross-chain or all-networks total is labelled as such.

## Explain in Place

- Every field and every metric gets an info control with a **title and one sentence**. Fee rows say what the fee is for.
- Next to each action, offer a "How does X work?" panel: a short summary, a callout for the main caveat, a flow diagram, and a pinned "Learn more" link to the docs. A new or high-authority feature opens with this explanation above its settings.
- Group settings in a labelled card with sensible defaults, and reveal advanced options progressively.
- Tooltips do not exist on touch devices and are often unreachable by keyboard. Use a control that opens on tap and focus, with an accessible name.

## Review and Multi-Step Flows

- Review in a drawer that keeps the form visible behind it. List what the user pays, receives, and is charged, each row with an explanation.
- Show the steps before starting: "Step 2 of 3 — Approve USDC". Name each wallet interaction for what it is (approve, permit, sign, stake), and say where the user must act ("Confirm in your wallet").
- State timing honestly before the user commits: instant or queued, and the expected settlement delay.
- A retry resumes from the failed step and says so ("Retry only runs the deposit; it never swaps again"). Completed steps are never repeated.
- If inputs changed while the user was reviewing, say what changed ("Your maximum amount updated to …") rather than failing at submit.

## Transaction Feedback

Give each lifecycle state one title and one plain sentence that says what the user should expect or do:

| State | Sentence pattern | Actions |
| --- | --- | --- |
| In progress | "sftUSD will appear in your wallet as soon as the network processes the transaction." | View in explorer |
| Successful | What changed, in the user's terms. | View in explorer, next step |
| Failed | "Review the parameters of your transaction and submit it once again." | Re-submit |
| Cancelled | "The transaction was cancelled. You can check the parameters and submit again." | Re-submit |

- Offer an explorer link only when a real transaction hash exists (see reference kinds in `web3-react-transaction-engine`).
- Wallet rejection is cancellation, shown calmly, with the form intact.
- Toasts stack, can be dismissed together, and can be muted — but errors and anything needing action are always shown. Announce them through live regions (`status` for progress, `alert` for failure).
- Asynchronous acknowledgements stay honest: "Cancel submitted — it will clear once confirmed."
- Activity and history persist across navigation and refresh, with per-row status and explorer links.

## Honest Data States

- Loading is a skeleton in the final layout, never a `0` or a previous account's value.
- Label lag instead of hiding it: "Updating…", "Delayed — this measurement is a few minutes old."
- A failed panel says what failed and how to recover ("Chart unavailable. Switch markets or refresh to retry.") without taking down the page.
- An empty state names the next action ("You haven't made any transactions — Buy & Stake").
- Poll faster while something is pending, slower when idle, and refresh on window focus.

## Surfaces and Layout

- Explanations, settings, and review live in a side drawer on desktop and a draggable bottom sheet on mobile, not in a route change that loses form state.
- The primary action is pinned to the bottom of a drawer or sheet and is always visible.
- Opening a drawer moves focus into it; closing returns focus to the trigger; Escape closes; background content is inert.
- On small screens, collapse dense visuals (a full chart becomes a sparkline with a "Full chart" link) and label collapsed groups.

## Preferences and Motion

- Offer language, display currency, theme, animation, and notification preferences in one global menu, remembered per device.
- Honor `prefers-reduced-motion` in CSS as well as through an in-app toggle. A user setting does not replace the system setting.

## Accessibility

- Every icon-only button has an accessible name ("Session deadline info", "Remove USDC").
- Tabs, menus, dialogs, and tooltips use the correct roles and keyboard behavior; prefer audited primitives over hand-rolled ones.
- Color is never the only signal: a risk or health value also has text or an icon.
- Focus is visible, hit targets are large enough on touch, and transaction outcomes are announced.

## Trust Surface

- Link risk, security, and audit documentation from the footer and from the relevant feature. Show the app version.
- Put protocol limits, queues, and circuit-breaker parameters where decisions are made, with definitions.
- Gate with terms only where required, and show when the terms were last updated.
- Warnings sit beside the decision they concern and state the concrete consequence. Follow `web3-react-dapp-security`; do not soften or delay a warning for flow smoothness.

## Copy as a System

- Keep all strings in one message catalog with ICU plurals and rich-text placeholders, so a clickable limit or an inline "turn off" is part of the sentence rather than concatenated.
- Map error codes (wallet, RPC, relayer, contract custom errors) to finite, user-facing messages with a next step. Never render a raw error string.
- Use one name for one concept everywhere ("Session", "Session fee"), and verbs that match the action on the button.

## Checklist

- [ ] A disconnected visitor sees live data and the full form; connecting preserves their input.
- [ ] Chain, tab, and selection are in the URL; prefill parameters are validated, applied once, and never auto-submit.
- [ ] The primary button comes from one tested function and always names the blocking reason.
- [ ] Amounts are strings parsed with token decimals; limits and minimums in copy are clickable.
- [ ] Compact numbers expose exact values and definitions; unlimited renders as `∞`; rates state their window.
- [ ] Each field, metric, and fee has an in-place explanation reachable by touch and keyboard.
- [ ] Multi-step flows show numbered, named steps and resume from the failed step.
- [ ] Each transaction state has a title, a sentence, and an action; explorer links require a real hash.
- [ ] Loading, stale, failed, and empty states are distinct and labelled.
- [ ] Drawers and sheets manage focus; icon buttons are named; reduced motion is honored in CSS.

## Source-Derived Patterns

Generalized from the Flying Tulip web app as shipped on 2026-12-07; see [Flying Tulip Research Notes](../../references/flying-tulip-patterns.md) for the observed screens, exact copy, and the places where this skill asks for more than the source does.

- Fully rendered product for disconnected visitors with "Connect Wallet" as the only gate; `?chainId=` and per-action routes as shareable state; documented one-shot deep-link parameters replayed after connect.
- Rich-text message placeholders that turn limits and minimums into input-filling controls, and an inline "turn off" inside an error sentence.
- Compact stat values with exact-value-and-definition tooltips; APY breakdown rows captioned with their formula and data source.
- "How does X work?" drawer per action (summary, callout, diagram, pinned "Learn more"); drawer on desktop, bottom sheet on mobile.
- Numbered review stepper naming approve/permit/action steps; four-state transaction copy with "View in Explorer" and "Re-submit"; stackable, mutable toasts that keep errors visible.

/**
 * Framework-agnostic session-key policy helpers.
 *
 * Copy this into an app-owned `web3/sessions` module. It deliberately does not
 * import React, Wagmi, Viem, storage, or a UI library: every function is pure,
 * so the session status, the execution path, and the primary button label can
 * be unit-tested exhaustively and derived from one place.
 *
 * The verifying contract is the authority. Mirror ITS field names, rounding,
 * and limit accounting when adapting these helpers; where this file has to
 * assume a rule (fee cap rounding, "0 means no call cap") the assumption is
 * stated on the function.
 */

export type Address = `0x${string}`

export const MAX_UINT256 = (1n << 256n) - 1n

/**
 * A limit granted as MAX_UINT256 is decremented by use, so "unlimited" cannot
 * be detected with equality. Anything at or above this threshold is displayed
 * as unlimited and is not worth re-reading for a remaining-amount label.
 */
export const UNLIMITED_THRESHOLD = 1n << 128n

export function isUnlimited(limit: bigint): boolean {
  return limit >= UNLIMITED_THRESHOLD
}

// ---------------------------------------------------------------------------
// Draft validation (the "Session Settings" form)
// ---------------------------------------------------------------------------

export type TokenLimit = { token: Address; limit: bigint }

export type SessionDraft = {
  validForSeconds: number
  maxFeeBps: number
  limits: ReadonlyArray<TokenLimit>
}

/** Product/server policy. A user choice may tighten it, never loosen it. */
export type SessionPolicy = {
  maxValidForSeconds: number
  maxFeeBps: number
  maxTokens: number
  allowedTokens: ReadonlyArray<Address>
  allowUnlimited: boolean
}

export type DraftIssue =
  | { field: 'expiry'; code: 'not-positive' | 'exceeds-policy' }
  | { field: 'fee'; code: 'out-of-range' | 'exceeds-policy' }
  | { field: 'limits'; code: 'empty' | 'too-many' }
  | { field: 'limits'; code: 'token-not-allowed' | 'duplicate-token' | 'zero-limit' | 'unlimited-not-allowed'; token: Address }

export function validateSessionDraft(draft: SessionDraft, policy: SessionPolicy): DraftIssue[] {
  const issues: DraftIssue[] = []

  if (!Number.isInteger(draft.validForSeconds) || draft.validForSeconds <= 0) {
    issues.push({ field: 'expiry', code: 'not-positive' })
  } else if (draft.validForSeconds > policy.maxValidForSeconds) {
    issues.push({ field: 'expiry', code: 'exceeds-policy' })
  }

  if (!Number.isInteger(draft.maxFeeBps) || draft.maxFeeBps < 0 || draft.maxFeeBps > 10_000) {
    issues.push({ field: 'fee', code: 'out-of-range' })
  } else if (draft.maxFeeBps > policy.maxFeeBps) {
    issues.push({ field: 'fee', code: 'exceeds-policy' })
  }

  if (draft.limits.length === 0) {
    issues.push({ field: 'limits', code: 'empty' })
  } else if (draft.limits.length > policy.maxTokens) {
    issues.push({ field: 'limits', code: 'too-many' })
  }

  const allowed = new Set(policy.allowedTokens.map((token) => token.toLowerCase()))
  const seen = new Set<string>()
  for (const { token, limit } of draft.limits) {
    const key = token.toLowerCase()
    if (!allowed.has(key)) {
      issues.push({ field: 'limits', code: 'token-not-allowed', token })
    }
    if (seen.has(key)) {
      issues.push({ field: 'limits', code: 'duplicate-token', token })
    }
    seen.add(key)
    if (limit <= 0n) {
      issues.push({ field: 'limits', code: 'zero-limit', token })
    } else if (isUnlimited(limit) && !policy.allowUnlimited) {
      issues.push({ field: 'limits', code: 'unlimited-not-allowed', token })
    }
  }

  return issues
}

/**
 * Parses a percentage typed into a form ("5", "2.5", "0.25") into basis points
 * without floating point. Returns undefined for anything that is not a
 * percentage in [0, 100] with at most two decimals.
 */
export function percentToBps(input: string): number | undefined {
  const match = /^(\d{1,3})(?:\.(\d{1,2}))?$/.exec(input.trim())
  if (!match) {
    return undefined
  }
  const whole = Number(match[1])
  const fraction = Number((match[2] ?? '').padEnd(2, '0'))
  const bps = whole * 100 + fraction
  return bps <= 10_000 ? bps : undefined
}

// ---------------------------------------------------------------------------
// Session status: derived from chain state, never from local storage
// ---------------------------------------------------------------------------

/** One fresh onchain read of the session record. Timestamps are unix seconds. */
export type SessionSnapshot = {
  /** Zero address when the session does not exist. */
  owner: Address
  delegate: Address
  validAfter: number
  validUntil: number
  /** 0 means "no call cap" in this template; mirror the contract's convention. */
  maxCalls: number
  callsUsed: number
  maxFeeBps: number
  revoked: boolean
}

export type SessionStatus =
  | 'active'
  | 'not-found'
  | 'wrong-owner'
  | 'revoked'
  | 'expired'
  | 'calls-exhausted'
  | 'not-yet-valid'
  /** The chain says the session is live, but this device cannot sign for it. */
  | 'key-unavailable'

const ZERO_ADDRESS = '0x0000000000000000000000000000000000000000'

function sameAddress(a: string, b: string): boolean {
  return a.toLowerCase() === b.toLowerCase()
}

export function classifySession(
  snapshot: SessionSnapshot | undefined,
  context: {
    account: Address
    nowSeconds: number
    /** Delegate address of the sealed key held on this device, if any. */
    localDelegate?: Address
    /** Head-room an intent needs to be signed, relayed, and mined before expiry. */
    minRemainingSeconds?: number
  },
): SessionStatus {
  if (!snapshot || sameAddress(snapshot.owner, ZERO_ADDRESS)) {
    return 'not-found'
  }
  if (!sameAddress(snapshot.owner, context.account)) {
    return 'wrong-owner'
  }
  if (snapshot.revoked) {
    return 'revoked'
  }
  if (snapshot.validUntil - (context.minRemainingSeconds ?? 0) <= context.nowSeconds) {
    return 'expired'
  }
  if (snapshot.maxCalls > 0 && snapshot.callsUsed >= snapshot.maxCalls) {
    return 'calls-exhausted'
  }
  if (snapshot.validAfter > context.nowSeconds) {
    return 'not-yet-valid'
  }
  if (!context.localDelegate || !sameAddress(context.localDelegate, snapshot.delegate)) {
    return 'key-unavailable'
  }
  return 'active'
}

/**
 * Whether the sealed local key for this session should be wiped. `not-found`
 * is only terminal once creation is no longer pending: a multisig owner can
 * take hours to execute the grant, and an RPC can lag a fresh transaction.
 * Wiping the local key never revokes onchain authority.
 */
export function shouldDiscardLocalKey(status: SessionStatus, options: { creationPending: boolean }): boolean {
  switch (status) {
    case 'revoked':
    case 'expired':
    case 'calls-exhausted':
    case 'wrong-owner':
      return true
    case 'not-found':
      return !options.creationPending
    case 'active':
    case 'not-yet-valid':
    case 'key-unavailable':
      return false
  }
}

// ---------------------------------------------------------------------------
// Limits and fees
// ---------------------------------------------------------------------------

/**
 * Remaining allowance to display while spends are submitted but unconfirmed.
 * Reconcile from chain on every confirmation; this is display state only.
 */
export function remainingAfterPending(onchainRemaining: bigint, pendingSpends: ReadonlyArray<bigint>): bigint {
  if (isUnlimited(onchainRemaining)) {
    return onchainRemaining
  }
  const pending = pendingSpends.reduce((total, spend) => total + spend, 0n)
  return pending >= onchainRemaining ? 0n : onchainRemaining - pending
}

/**
 * Smallest action amount for which `fee` fits under a fee cap expressed in
 * basis points of the action amount, assuming the contract checks
 * `fee * 10_000 <= amount * maxFeeBps`. Returns undefined when no amount can
 * satisfy the cap. Fee and amount must be in the same token base units.
 */
export function minAmountForFeeCap(fee: bigint, maxFeeBps: number): bigint | undefined {
  if (fee <= 0n) {
    return 0n
  }
  if (!Number.isInteger(maxFeeBps) || maxFeeBps <= 0) {
    return undefined
  }
  const bps = BigInt(maxFeeBps)
  return (fee * 10_000n + bps - 1n) / bps
}

// ---------------------------------------------------------------------------
// Execution path: one decision that the button, stepper, and fee row render
// ---------------------------------------------------------------------------

export type ExecutionPath =
  /** Delegate signs an intent; no wallet prompt. */
  | { path: 'session' }
  /** Owner must grant a new session first; show it as a step, then run the intent. */
  | {
      path: 'create-session'
      reason: Exclude<SessionStatus, 'active' | 'not-yet-valid'> | 'limit-insufficient'
    }
  /** Ordinary wallet transaction. Always available; the session is an optimization. */
  | {
      path: 'wallet'
      reason: 'sessions-off' | 'sessions-unsupported' | 'fee-quote-unavailable' | 'outlives-session'
    }
  /** The session path cannot run as entered; offer the fix and the wallet path. */
  | { path: 'blocked'; reason: 'fee-exceeds-cap'; minAmount: bigint | undefined }
  | { path: 'blocked'; reason: 'session-not-yet-valid' }

export function selectExecutionPath(input: {
  /** Deployment exists, feature flag on, relayer healthy, secure key storage available. */
  sessionsSupported: boolean
  /** The user's "Use sessions" preference. */
  sessionsEnabled: boolean
  status: SessionStatus
  amount: bigint
  /** Relayer fee in the action token's base units; undefined when no fresh quote exists. */
  fee: bigint | undefined
  /** Effective cap: the lower of the session's cap and the product's cap. */
  maxFeeBps: number
  /** Allowance the action consumes, by the contract's accounting (amount, or amount + fee). */
  requiredAllowance: bigint
  /** Remaining session allowance for the token; undefined when the token is not in scope. */
  remainingAllowance: bigint | undefined
  /** For resting orders: when the signed action stops being executable. */
  actionExpiresAt?: number
  sessionValidUntil?: number
}): ExecutionPath {
  if (!input.sessionsSupported) {
    return { path: 'wallet', reason: 'sessions-unsupported' }
  }
  if (!input.sessionsEnabled) {
    return { path: 'wallet', reason: 'sessions-off' }
  }
  if (input.fee === undefined) {
    return { path: 'wallet', reason: 'fee-quote-unavailable' }
  }

  const minAmount = minAmountForFeeCap(input.fee, input.maxFeeBps)
  if (minAmount === undefined || input.amount < minAmount) {
    return { path: 'blocked', reason: 'fee-exceeds-cap', minAmount }
  }

  if (input.status === 'not-yet-valid') {
    return { path: 'blocked', reason: 'session-not-yet-valid' }
  }
  if (input.status !== 'active') {
    return { path: 'create-session', reason: input.status }
  }

  if (
    input.actionExpiresAt !== undefined &&
    input.sessionValidUntil !== undefined &&
    input.actionExpiresAt > input.sessionValidUntil
  ) {
    return { path: 'wallet', reason: 'outlives-session' }
  }

  if (input.remainingAllowance === undefined || input.remainingAllowance < input.requiredAllowance) {
    return { path: 'create-session', reason: 'limit-insufficient' }
  }

  return { path: 'session' }
}

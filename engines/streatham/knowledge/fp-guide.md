# False-positive discipline

Adapted from fourfold's `docs/AVOIDING-FALSE-POSITIVES.md` (Taylor Hornby, 2026; dual-licensed
Apache-2.0 / MIT — see `LICENSE-MIT-fourfold`). Rewritten and shortened for Streatham's claim
model. The patterns and the severity ceilings are fourfold's; the gate language is Streatham's.

This is a starting point, not a classifier. An issue that resembles a pattern below can still be
real: the only test is whether a realistic attacker, in the deployment the target is built for,
can reach the code and produce the consequence. A real bug with no security consequence is still
a valid **informational** finding. Only a claim that describes no real defect at all is invalid.

## The one question

**Can a real attacker, acting within the threat model, make this code produce a consequence for
real users?**

If the answer needs "assuming the attacker can already run code as the server", "assuming the
operator enables an explicitly dangerous flag", or "assuming a component that enforces the
invariant is absent", the claim is not yet a vulnerability. Say which assumption fails and why.

Rate a library, protocol component or pre-release target as if deployed as intended. A soundness
bug in a proof-system library is Critical when the systems built for it would accept forged
proofs, even if nobody has integrated it yet. "No users yet" is not a severity reduction.

## Patterns that are usually false positives

### 1. An assumption the system guarantees

Code trusts a size, a unique key, a nonce, an ordering or a type because another layer enforces
it: the database's primary-key constraint, consensus rules, the TLS stack, a constructor that
runs once. The claim must show how an attacker violates the guarantee, not merely that the code
relies on it.

*Real:* user input assumed to be a valid integer. *Not real:* a database id assumed unique.

### 2. Localhost or same-privilege boundary

A service reachable only on loopback, a unix socket, an unexported Android component, an
`internal` Solidity function, a same-namespace sidecar. Intercepting these requires a compromise
that already defeats the asset being protected.

*Real:* a `localhost`-bound admin service proxied to the internet by the deployment.
*Not real:* an unencrypted connection to a database on the same host.

### 3. Reconnaissance presented as impact

Stack traces, version banners, directory listings of public assets, request timings on public
data. These help an attacker look; they do not by themselves cross a boundary.

*Real:* an error body containing a session token, a query with another user's row, or a secret.
*Not real:* a stack trace with function names and no values.

### 4. Test, debug and example code

Fixtures, mocks, `examples/`, disabled debug paths, test-only contracts. Check that the code is
on a path the deployment actually runs before assigning any severity.

*Real:* a debug bypass compiled into the release build, or a production key in a fixture that is
deployed.
*Not real:* a hardcoded password in `tests/fixtures/`.

### 5. Impractical exhaustion

A DoS that needs more bandwidth, memory or time than the attacker gains, or that infrastructure
(proxy timeouts, OS limits, rate limits) stops first. The useful question is amplification: how
many resources does one unit of attacker input consume?

*Real:* a 1 KB request causing a 1 GB allocation, or one connection blocking a global lock.
*Not real:* downloading the database slowly, or opening many connections each of which the
kernel caps.

### 6. Intentional design

A public endpoint with no auth, a stateless service without CSRF protection, an immutable
contract without an admin pause, client-side physics with server validation of the economy.
"Fixing" it would change the product, not repair a defect.

*Real:* a missing ownership check on a private object. *Not real:* no auth on a public catalogue.

### 7. A configuration nobody uses

The issue exists only when an operator enables an explicitly insecure mode, and the safe mode is
the default. Name the configuration and show it is the deployed one; otherwise the severity is
at most the severity of opting into danger.

*Real:* TLS verification disabled by default. *Not real:* a `--dangerously-skip-permissions`
flag that says what it does.

### 8. The attacker is already inside

Root can edit system files; a process that can read another process's memory can already read its
secrets; a local database readable only by the app's user is protected by the OS account. Look
instead for escalation: can a normal user reach the root-only operation?

*Real:* a world-readable file containing production credentials. *Not real:* a root-only file
containing them.

### 9. A feature that would obviously be broken

If the claimed defect existed, the product would not start, every payment would fail, or no user
could log in — and someone would have noticed. Ask whether the feature has ever worked.

*Real:* a payment validation bypass that leaves successful payments intact.
*Not real:* a missing database URL that would make every request fail.

### 10. Deployment assumptions

World-readable files in a single-user container, pod-to-pod traffic inside a network policy,
secrets in environment variables managed by the orchestrator. The finding is the deployment that
exposes them, not the pattern in isolation.

*Real:* secrets committed to a public repository. *Not real:* secrets in a managed secret store.

## Edge cases where the pattern is wrong

- **Shared network namespaces** make `localhost` reachable from another container.
- **SSH tunnels, port forwarding and remote development** turn a loopback service into a remote one.
- **Reverse proxies** sometimes forward a loopback service to a public interface.
- **Libraries** are deployed by their callers; "not running yet" does not lower a soundness bug.
- **A control that exists but is bypassable** is not a mitigation. Read the control before
  crediting it.

## Severity ceiling

| What the attacker actually achieves | Maximum |
|---|---|
| Real defect, no security consequence (logic, performance) | Informational |
| Reads public or non-sensitive data | Informational |
| Learns internals only (recon) | Low |
| DoS at significant cost or with partial availability loss | Medium |
| Reads other users' sensitive data; violates an integrity guarantee | High |
| Moves funds; compromises many users or the protocol itself | Critical |

Severity is impact, not likelihood. A Critical that needs an unlikely precondition is still
Critical in impact and should say so in `trigger_preconditions`; do not inflate a Low because the
bug is easy to reach.

## Before submitting

- The attacker path is stated, not implied, and every step is inside the threat model.
- The consequence is named in terms of data, money, authority or availability.
- The code is on a path the deployment runs.
- No existing control enforces the invariant the claim says is missing — and if one does, the
  claim says how it is bypassed.
- The evidence resolves to `file:line` in the target and supports the mechanism, not just the
  pattern.
- The claim does not rely on the target being obviously broken in a way users would have noticed.

A finding outside the signed scope is still a finding; report it as out-of-scope rather than
discarding it, and never expand scope to make it actionable.

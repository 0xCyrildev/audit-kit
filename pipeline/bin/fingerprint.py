#!/usr/bin/env python3
"""fingerprint - deep codebase study + value/data-flow fingerprinting BEFORE a hunt.

Before hypotheses, understand the SYSTEM: how money and data enter it, how they
can leave, what accounting tracks them, and what guards the exits. The best
exploit is almost always a path where value leaves without a matching entry, or
where the accounting that should balance it is fed by a parameter instead of a
measured delta, or where a guard is missing on a source.

This produces, per target:
  1. STACK FINGERPRINT   language, framework, architecture (proxy/upgradeable,
                         token standard, DeFi protocol type, oracle dependence)
  2. VALUE FLOWS         sinks (value IN), sources (value OUT), accounting state
  3. GUARD MAP           which sources are access-controlled / checked / bounded,
                         and which are protected only by call ordering (CEI)
  4. EXPLOIT PATHS       candidate paths, each ATTRIBUTED to a file:line so the
                         hunter can open the exact spot:
                           unguarded-source    value-OUT with no gate at all
                           cei-violation       external value call before the
                                               state it should have written first
                           share-inflation     shares minted from a parameter with
                                               no dust/dead-shares/zero-shares gate
                           oracle-unfreshed    round data read with no staleness,
                                               round-completeness or positivity check
                           weak-entropy        an outcome decided by block.timestamp
                                               / prevrandao / blockhash
                           source-sink-imbalance, accounting-manipulation (file-level)

These become pre-hunt hypotheses: the fingerprint tells the hunter WHERE the
value is and WHERE it can leak, so the blindspot/crossref/proofread passes have
a map to work from.

Accuracy contract: a path is emitted only when the discriminating evidence is
absent — the fixed variant of every benchmark fixture must stay unflagged
(benchmark/fixtures, `make benchmark`).

Usage:
    python3 bin/fingerprint.py <target-dir> [--engagement <dir>] [--json out.json]
"""
from __future__ import annotations

import argparse
import bisect
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

SKIP_DIRS = {"deprecated", "_vendor", "vendor", "mocks", "mock", "test", "tests",
             "harness", "script", "scripts", "foundry", "interfaces", "spec",
             "lib", "node_modules", "broadcast"}
EXTENSIONS = {".sol", ".rs", ".move"}

# Value sinks (IN) and sources (OUT) are classified from the parsed function
# definition — name rules + mods in SINK_NAME_RULES / SOURCE_NAME_RULES below —
# with three call-site shapes (CALLSITE_* ) still read from the text. The old
# SINK_PATTERNS / SOURCE_PATTERNS tables were ~28 full-text regex passes per
# file and duplicated each other (two `stake` rules); one definition parse
# replaces them all.

# --- accounting: state that tracks value ---
ACCOUNTING_PATTERNS = [
    (re.compile(r"mapping\(address\s*=>\s*uint\w*\)\s*(private\s+)?(public\s+)?\w*[Bb]alance"),
     "balance-mapping"),
    (re.compile(r"mapping\(address\s*=>\s*uint\w*\)\s*\w*[Ss]hares"), "shares-mapping"),
    (re.compile(r"\btotalSupply\b|\btotalShares\b|\btotalPooledEther\b|\btotalAssets\b"),
     "total-supply"),
    (re.compile(r"\blockedEther\w*|\bstagedBalance\b|\bpendingEther\b"), "locked/staged-ether"),
    (re.compile(r"\buint\w*\s+(public\s+)?\w*[Bb]alance\b"), "balance-var"),
]
# --- guards ---
GUARD_PATTERNS = [
    (re.compile(r"onlyOwner|onlyRole|onlyAdmin|onlyOperator|_checkRole|auth\b"),
     "access-control"),
    (re.compile(r"nonReentrant|ReentrancyGuard|_lock\b|whenNotLocked"), "reentrancy-guard"),
    (re.compile(r"require\(|revert\s|if\s*\("), "checks"),
    (re.compile(r"whenResumed|whenNotPaused|_checkResumed|whenDepositsNotPaused"), "pause-gate"),
    (re.compile(r"_isReportFresh|freshReport|REPORT_FRESHNESS|latestReportTimestamp"),
     "freshness-gate"),
]

STACK_MARKERS = [
    (re.compile(r"pragma solidity\s+(\S+)"), "solidity"),
    (re.compile(r"import.*@openzeppelin|oz\.|openzeppelin"), "openzeppelin"),
    (re.compile(r"import.*forge-std|import.*forge/std|Test\s+is"), "foundry"),
    (re.compile(r"import.*@pancakeswap|@uniswap|@aave|@liquity|@morpho"), "defi-protocol-deps"),
    (re.compile(r"Ownable|AccessControl"), "access-control-lib"),
    (re.compile(r"UUPSUpgradeable|Initializable|Upgradeable|proxy"), "upgradeable/proxy"),
    (re.compile(r"ERC20|IERC20"), "erc20"),
    (re.compile(r"ERC721|IERC721"), "erc721"),
    (re.compile(r"delegatecall"), "delegatecall"),
    (re.compile(r"assembly\s*\{"), "inline-assembly"),
    (re.compile(r"SafeERC20|safeTransfer"), "safe-erc20"),
    (re.compile(r"CREATE2|create2|clone|Clones"), "minimal-proxy/clone"),
]

# value-moving names for per-function analysis. OUT names feed unguarded_sources
# (value can LEAVE ungated); IN names are analysed only for share-inflation shape
# — a permissionless deposit is normal, so an unguarded deposit is not a lead.
VALUE_OUT_RE = re.compile(
    r"withdraw|burn|claim|redeem|payout|exit|settle|send|transfer|execute|repay|"
    r"borrow|unstake|unwrap|swap|sweep|skim|harvest|distribute|relay|liquidate|"
    r"seize|slash|refund|reward|kick", re.I)
VALUE_IN_RE = re.compile(r"deposit|mint|stake|addliquidity|join|fund|supply|lend", re.I)


def _value_moving(name: str) -> bool:
    """Body worth extracting: the function can move value in either direction."""
    return bool(VALUE_OUT_RE.search(name) or VALUE_IN_RE.search(name))

# external value-call shapes (the "interaction" half of CEI)
EXT_VALUE_CALL_RE = re.compile(r"\.call\{\s*value|\.transfer\s*\(|\.send\s*\(|"
                               r"safeTransferETH|sendValue")
# text-level gate: files without any of these cannot contain an interaction,
# so the interprocedural sender pre-pass is skipped for them (.transfer is
# the dot-prefix superset of `.transfer (` — the spaced variant matches the
# regex but would miss a paren-suffixed needle)
EXT_VALUE_NEEDLES = (".call{", ".transfer", ".send(", "safeTransferETH",
                     "sendValue")
# first state write in a body (the "effects" half) — mapping element write,
# compound assign, or zeroing
STATE_WRITE_RE = re.compile(r"\]\s*(\+=|-=|=)|\b\w+\s*=\s*0\b")
# frame-local declarations: a write to a memory/calldata binding is not a
# contract state write and cannot be the "effect" half of CEI
# (Bizness createLock: `_whitelist[0] = _token` precedes `_feeHandler(...)` —
#  a memory write, while `locks[_id] = ...` after the call is the real effect)
_MEM_DECL_RE = re.compile(r"\b(?:memory|calldata)\s+(\w+)\b")

# oracle reads and the tokens that prove the read was validated
ORACLE_READ_RE = re.compile(r"latestRoundData|latestAnswer|getRoundData|"
                            r"latestRound\b|consult\s*\(", re.I)
# freshness PROOFS only. `price > 0` was here and hid a real incident
# (edel-xstock: AaveOracle's `if (price > 0)` is a zero-answer sanity check —
# a stale price is still > 0, so it must never suppress the hit). Removed on
# replay evidence; a suppressor has to be strict, never generous.
ORACLE_CHECK_RE = re.compile(r"updatedAt|answeredInRound|staleness|STALE|maxAge|"
                             r"freshness|FRESH|roundId|"
                             r"block\.timestamp\s*-", re.I)

# Spot-AMM price reads (knowledge class 1: price from a source that can move
# in the same block). Evidence from incident replay: HoldSafe prices staking
# amounts from `router.getAmountsOut` inside getUSDTFromTokenAmount /
# getTokenAmountFromUSDT — valuation, not execution. The pool-execution verbs
# are skipped by name because quote-then-swap is their NORMAL pattern.
SPOT_READ_RE = re.compile(r"\.\s*(?:getAmountsOut|getReserves|slot0)\s*\(")
POOL_OP_RE = re.compile(
    r"swap|liquidity|quote|flash|collect|join|exit|provide|rebalance|route"
    r"|^sync$|^skim$|^mint$|^burn$", re.I)
SPOT_NEEDLES = ("getAmountsOut", "getReserves", "slot0")


def _spot_price(fname: str, body: str) -> bool:
    """Is this function pricing a decision from DEX spot state?

    A spot read inside swap/mint/liquidity plumbing is the pool doing its
    job; the same read in a valuation/conversion/decision function is the
    class-1 oracle shape — one flash-loan block moves the outcome unless a
    TWAP window or deviation bound is enforced.
    """
    if POOL_OP_RE.search(fname):
        return False
    return bool(SPOT_READ_RE.search(body))

# randomness sources that must never decide an outcome
WEAK_ENTROPY_RE = re.compile(r"block\.prevrandao|blockhash\s*\(|\bdifficulty\b")
# block.timestamp in a branch/decision that is NOT an inequality (deadline) test
# (timestamp decisions are judged per-statement in _weak_entropy — a single
# file-level regex cannot tell a deadline check from a grind, and got both
# wrong on real code)

# share-inflation shape: shares credited from a parameter via a division
SHARES_WRITE_RE = re.compile(r"\b\w*[Ss]hares?\s*\[[^\]]+\]\s*(\+=|-=|=)|"
                             r"\b\w*[Ss]hares?\s*\+=|minted\s*\+=")
DIVISION_RE = re.compile(r"/\s*(address\(this\)\.balance|totalShares|totalAssets|"
                         r"totalSupply|\w*[Bb]alance|\w*[Tt]otal)")
SHARES_GATE_RE = re.compile(r"DEAD|dead|dust|DUST|MIN_|minShares|minted\s*>\s*0|"
                            r"shares\s*>\s*0|require\s*\(\s*\w+\s*>\s*0", re.I)


# Conservative substring prefilters. A regex that cannot match must not be
# allowed to walk the whole file: the three "lead" scans alone cost ~0.4ms/KB
# and are absent from most files. Every needle set is a SUPERSET trigger —
# if the regex could match, its literal must be present — so a prefilter hit
# only ever costs a scan it was going to pay for anyway.
STACK_NEEDLES = (
    "pragma", "openzeppelin", "oz.", "forge-std", "forge/std", "Test",
    "Ownable", "AccessControl", "Upgradeable", "Initializable", "proxy",
    "ERC20", "ERC721", "delegatecall", "assembly", "SafeERC20", "safeTransfer",
    "CREATE2", "create2", "clone", "@uniswap", "@aave", "@pancakeswap",
    "@liquity", "@morpho",
)
ACCT_NEEDLES = (
    "mapping", "totalSupply", "totalShares", "totalPooledEther", "totalAssets",
    "lockedEther", "stagedBalance", "pendingEther", "balance", "Balance",
)
GUARD_NEEDLES = (
    "only", "auth", "nonReentrant", "ReentrancyGuard", "_lock", "when",
    "require", "revert", "if(", "if ", "_isReportFresh", "freshReport",
    "REPORT_FRESHNESS", "latestReportTimestamp",
)
CALL_NEEDLES = ("transferFrom", ".call{", "safeTransfer", ".transfer",
                "_sendValue", "sendValue", "_sendETH")
ORACLE_NEEDLES = ("latestRoundData", "latestAnswer", "getRoundData",
                  "latestRound", "consult")
ENTROPY_NEEDLES = ("block.prevrandao", "blockhash", "difficulty")
TS_NEEDLES = ("block.timestamp",)


def _any_in(text: str, needles) -> bool:
    return any(n in text for n in needles)


def _iter_source(root: Path):
    """Yield (path, rel) for source files, pruning skip dirs AT WALK TIME.

    The old form rglob'd the whole tree — descending into lib/, node_modules/,
    test/ — and filtered afterwards, then called relative_to() a second time
    in the caller. One walk, one relative path, subtrees never entered.
    """
    exts = tuple(EXTENSIONS)
    root_s = str(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d not in SKIP_DIRS and not d.startswith("test")]
        for fn in filenames:
            if fn.startswith("test") or not fn.endswith(exts):
                continue
            full = dirpath + "/" + fn
            yield Path(full), full[len(root_s) + 1:]


def _line_index(text: str) -> list:
    """Offsets of every newline — O(log n) line lookups instead of O(n) count."""
    return [m.start() for m in re.finditer("\n", text)]


def _strip_comments(text: str) -> str:
    """Blank out comments IN PLACE (length- and newline-preserving).

    A comment must never satisfy a check: the oracle fixture's Buggy.sol
    literally says `// no updatedAt / answeredInRound check`, and that text
    made the freshness regex match — the comment suppressed the hit. We were
    fooled by a code comment once before (see decepticon-lessons.md), so all
    analysis runs on stripped text. Offsets and line numbers are unchanged
    because every comment character becomes a space (newlines kept), and
    string literals are matched first so `//` inside a URL does not eat the
    line. One compiled pass — the per-character version cost more than the
    two full-tree reads it replaced. Files with no comment markers skip it.
    """
    if "//" not in text and "/*" not in text:
        return text

    def repl(m: re.Match) -> str:
        s = m.group(0)
        if s[0] == "/":                       # a comment: blank it, keep newlines
            return _NONLINE_RE.sub(" ", s)
        return s                             # string literal: byte-for-byte
    return _STRIP_RE.sub(repl, text)


_STRIP_RE = re.compile(r'//[^\n]*|/\*[\s\S]*?(?:\*/|$)|"(?:\\.|[^"\\])*"')
_NONLINE_RE = re.compile(r"[^\n]")
_PAREN_RE = re.compile(r"[()]")
_BRACE_RE = re.compile(r"[{}]")
_HEADER_RE = re.compile(r"[^{;]*\{")

# sink/source classification by FUNCTION NAME + mods — one parse of the
# definition instead of ~28 full-text regex passes per file. Two combined
# alternations (one finditer per function) replace 32 per-function searches;
# a name can match several categories (`withdrawAndClaim`), which finditer
# preserves. Call-site shapes (transferFrom, call{value, .transfer) still
# need the text.
SINK_NAME_RE = re.compile(
    r"(deposit|mint|fund|stake|join|addliquidity|payable)", re.I)
SINK_NAME_MAP = {
    "deposit": "deposit", "mint": "mint", "fund": "fund", "stake": "stake",
    "join": "join", "addliquidity": "add-liquidity", "payable": "payable-fn",
}
SOURCE_NAME_RE = re.compile(
    r"(withdraw|burn|claim|redeem|payout|exit|settle|sweep|skim|harvest|"
    r"distribute|relay|liquidat|seize|slash|refund)", re.I)
SOURCE_NAME_MAP = {
    "withdraw": "withdraw", "burn": "burn", "claim": "claim",
    "redeem": "redeem", "payout": "payout", "exit": "exit",
    "settle": "settle", "sweep": "sweep", "skim": "skim",
    "harvest": "harvest", "distribute": "distribute", "relay": "relay",
    "liquidat": "liquidate", "seize": "seize", "slash": "slash",
    "refund": "refund",
}
# call-site value shapes (text-level)
CALLSITE_SINK_RES = [(re.compile(r"transferFrom\s*\("), "transferFrom-in")]
CALLSITE_SOURCE_RES = [
    (re.compile(r"\.call\{\s*value"), "call{value}"),
    (re.compile(r"safeTransfer\s*\(|\.transfer\s*\("), "transfer-out"),
    (re.compile(r"_sendValue|sendValue|_sendETH"), "send-value"),
]


def _ln(newlines: list, pos: int) -> int:
    return bisect.bisect_right(newlines, pos) + 1


def _cei_participants(text: str) -> tuple:
    """(senders, callers) for interprocedural CEI, in one header walk.

    senders: functions whose definition contains an external value call.
    callers: functions whose definition contains a call site of a sender —
    the value call may live one frame down (Bizness createLock calls
    _feeHandler, which does the .call{value:}, and only then writes locks[_id]).

    The definition is approximated as [header_start, next_header_start):
    Solidity cannot nest functions, so the slice ends where the next one
    begins. Only called when the file contains an EXT_VALUE needle, so files
    with no value call never pay for the walk. Both sets widen `want` — a
    caller's body is exactly what the CEI ordering check needs, whatever its
    name says about value movement.
    """
    heads = [(m.start(), m.group(1)) for m in
             re.finditer(r"\bfunction\s+(\w+)\s*\(", text)]
    slices = []
    senders = set()
    for i, (pos, name) in enumerate(heads):
        end = heads[i + 1][0] if i + 1 < len(heads) else len(text)
        sl = text[pos:end]
        slices.append((name, sl))
        if EXT_VALUE_CALL_RE.search(sl):
            senders.add(name)
    if not senders:
        return senders, set()
    sender_re = re.compile(r"\b(?:%s)\s*\(" %
                           "|".join(sorted(map(re.escape, senders))))
    callers = {name for name, sl in slices if sender_re.search(sl)}
    return senders, callers


def _iter_functions(text: str, want_body=None):
    """Yield (name, args, mods, body, start_offset) for every function DEFINITION.

    Header scanning is delimiter-only (compiled finditer over `()`/`{}`, so the
    C engine does the walking and the Python loop only sees delimiters), and the
    common case — no nested parens in the argument list — jumps straight to the
    first `)`. `body` is None when the caller did not ask for it (the name/mods
    are enough to classify sinks and sources) or when the function is an
    interface declaration with no body.
    """
    for m in re.finditer(r"\bfunction\s+(\w+)\s*\(", text):
        name = m.group(1)
        i = m.end()          # just after '('
        # fast path: no '(' between here and the first ')' => args are flat
        close = text.find(")", i)
        nested = text.find("(", i)
        if close != -1 and (nested == -1 or close < nested):
            args = text[i:close]
            j = close + 1
        else:                # function-typed params / nested expressions
            depth, j = 1, i
            for pm in _PAREN_RE.finditer(text, i):
                if pm.group() == "(":
                    depth += 1
                else:
                    depth -= 1
                    if depth == 0:
                        j = pm.end()
                        break
            else:
                continue
            args = text[i:j - 1]
        # header: everything up to the body's '{', or a ';' => declaration only
        hm = _HEADER_RE.match(text, j)
        if not hm:
            continue
        mods = text[j:hm.start() + hm.group(0).rfind("{")]
        body_start = hm.end() - 1
        body = None
        if want_body is None or want_body(name):
            depth = 0
            for bm in _BRACE_RE.finditer(text, body_start):
                if bm.group() == "{":
                    depth += 1
                else:
                    depth -= 1
                    if depth == 0:
                        body = text[body_start:bm.end()]
                        break
        yield name, args, mods, body, m.start()


def _has_guard(mods: str, body: str) -> bool:
    """Guard evidence for a value-moving function.

    Signature modifiers are the strongest evidence; body-level checks count too
    when they bind the CALLER correctly (msg.sender / _msgSender, not tx.origin),
    pin an authority (owner/impl/admin/role), or enforce a caller-supplied floor
    (minOut / dust / dead-shares). A require on tx.origin is deliberately NOT
    guard evidence — that is the phishing hole itself.
    """
    if re.search(r"onlyOwner|onlyRole|onlyAdmin|onlyOperator|onlyExecutor|"
                 r"onlyGovernance|onlyKeeper|onlyStrategist|onlyGuardian|"
                 r"nonReentrant|whenResumed|whenNotPaused|_checkResumed|"
                 r"whenDepositsNotPaused|_auth|_checkRole|_authorize|_requireRole|"
                 r"only\w+", mods):
        return True
    if not re.search(r"\brequire\s*\(|\brevert\b|\bif\s*\(", body):
        return False
    if re.search(r"(require|if|requireNot)\s*\([^)]*(msg\.sender|_msgSender\s*\()",
                 body, re.I):
        return True
    if "tx.origin" in body:
        return False   # tx.origin auth is the bug, not the guard
    if re.search(r"(require|if)\s*\([^)]*\b(owner|impl|admin|role|governor|"
                 r"guardian|master|controller|strategy|vault)\b", body, re.I):
        return True
    if re.search(r"(require|if)\s*\([^)]*(\bmin\b|minOut|minAmount|MIN_|"
                 r"DEAD|dead|dust)", body):
        return True
    return False


def _first_state_write(body: str, args: str = ""):
    """First CONTRACT-state write in a body, or None.

    Frame-local writes are not effects: a write to a memory/calldata-declared
    binding (`_whitelist[0] = t`) settles nothing a re-entrant call can read,
    so it must not be mistaken for the "effects" half of CEI — nor mask the
    real state write that follows the interaction (Bizness createLock).
    """
    mem = set(_MEM_DECL_RE.findall(args)) | set(_MEM_DECL_RE.findall(body))
    for m in STATE_WRITE_RE.finditer(body):
        if m.group(0)[0] == "]":
            # element write: base identifier sits before the '['
            bm = re.search(r"(\w+)\s*\[[^\[\]]*$", body[:m.start()])
            base = bm.group(1) if bm else None
        else:
            base = re.match(r"\w+", m.group(0)).group(0)
        if base and base in mem:
            continue
        return m
    return None


def _cei_state(body: str, sender_re=None, args: str = "") -> str:
    """Interaction-vs-effects ordering for a body that sends value.

    Returns "violated" (an external value call — direct, or via a same-file
    sender function — precedes the first contract-state write), "satisfied"
    (effects written first), or "n/a" (no interaction / no state write).
    Ordering is a control: a CEI-satisfied function is not an unguarded source,
    and a violated one is its own exploit path.

    `sender_re` matches call sites of functions in the same file whose bodies
    hold the value call: the interaction may live one frame down (Bizness
    createLock calls _feeHandler, which does the .call{value:}, then writes
    locks[_id]).
    """
    call = EXT_VALUE_CALL_RE.search(body)
    if sender_re is not None:
        m = sender_re.search(body)
        if m and (call is None or m.start() < call.start()):
            call = m
    if not call:
        return "n/a"
    write = _first_state_write(body, args)
    if write is None:
        return "n/a"
    return "violated" if call.start() < write.start() else "satisfied"


def _share_inflation(body: str) -> bool:
    """Shares credited from a caller parameter through a division, ungated."""
    if not (SHARES_WRITE_RE.search(body) and DIVISION_RE.search(body)):
        return False
    return not SHARES_GATE_RE.search(body)


def _oracle_unfreshed(body: str) -> bool:
    return bool(ORACLE_READ_RE.search(body)) and not ORACLE_CHECK_RE.search(body)


def _statement_bounds(body: str, pos: int) -> tuple:
    """[start, end) of the statement containing pos (delimited by ; { })."""
    s = -1
    for c in ";{}":
        p = body.rfind(c, 0, pos)
        if p > s:
            s = p
    e = len(body)
    for c in ";{}":
        p = body.find(c, pos)
        if p != -1 and p < e:
            e = p
    return s + 1, e


_ENTROPY_ARITH_RE = re.compile(r"[%*/]")
_TS_BRANCH_RE = re.compile(r"\bif\s*\(|\?")
_TS_OCCURRENCE_RE = re.compile(r"block\.timestamp")
_DEADLINE_OPS_RE = re.compile(r"[<>]")
_ENTROPY_ASSIGN_RE = re.compile(r"([A-Za-z_]\w*)\s*=(?!=)")


def _entropy_var_flow(body: str, pos: int) -> bool:
    """Two-step grind: entropy assigned to a var, reduced LATER.

    Found by incident replay: ATMBlindBox's LotteryV2 does
    `seed = blockhash(n)` in one statement and `uint(seed) % totalTickets`
    in another — the statement-local rule saw no arithmetic next to the
    entropy token and stayed silent on a textbook RNG. Var-flow: if the
    statement carrying the entropy token assigns a variable, and that
    variable is later divided/multiplied/modulo'd in this body, it is a
    grind. Only blockhash/prevrandao/difficulty get this treatment — a
    timestamp var used in arithmetic (fee = amount * t / DAY) is routine
    math, not an outcome.
    """
    s, e = _statement_bounds(body, pos)
    m = _ENTROPY_ASSIGN_RE.search(body[s:e])
    if not m:
        return False                    # integrity check or bare expression
    var = re.escape(m.group(1))
    return bool(re.search(rf"\b{var}\b[^;]{{0,80}}[%*/]|[%*/][^;]{{0,80}}\b{var}\b",
                          body))


def _weak_entropy(body: str) -> bool:
    """Does this body decide an outcome from unmanipulable-poor entropy?

    Precision-first: two false-positive classes were found on real code and
    are excluded deliberately.

      blockhash/prevrandao/difficulty only count when they are REDUCED by
      arithmetic (the grind shape). A bare comparison is an integrity check —
      Lido's DepositSecurityModule does `blockhash(blockNumber) != blockHash`
      to REJECT a bad block, which is the opposite of using it as a seed.

      block.timestamp only counts inside a branch (if / ternary) whose
      statement has no < or > — a deadline or range check (`if (block.timestamp
      >= EXPIRE_SINCE) revert`) is legitimate time handling, not an outcome.
      A timestamp merely stored or passed as an argument decides nothing.

    The benchmark's Buggy fixture (`if (block.timestamp % 7 == 0) winner = ...`)
    still trips both halves; its Fixed commit-reveal does not.
    """
    for m in WEAK_ENTROPY_RE.finditer(body):
        s, e = _statement_bounds(body, m.start())
        if _ENTROPY_ARITH_RE.search(body[s:e]):
            return True
        if _entropy_var_flow(body, m.start()):
            return True              # two-step: seed = blockhash(..); seed % n
    for m in _TS_OCCURRENCE_RE.finditer(body):
        s, e = _statement_bounds(body, m.start())
        stmt = body[s:e]
        if _DEADLINE_OPS_RE.search(stmt):
            continue                      # deadline / range check
        if not _TS_BRANCH_RE.search(stmt):
            continue                      # stored or cast: decides nothing
        before = body[s:m.start()].rstrip()
        if not re.search(r"\bif\s*\($", before):
            # `if (block.timestamp ...` is the decision itself — the '(' is the
            # branch's own paren. Any OTHER '(' means the timestamp is an
            # argument to a call or cast (`f(block.timestamp)`, `uint64(...)`)
            # and decides nothing.
            pm = re.search(r"(\S)$", before)
            if pm and pm.group(1) == "(":
                continue
        return True
    return False


def scan_target(root: Path) -> tuple[dict, dict]:
    """One pass over the tree: stack fingerprint + value flows together.

    The old shape read every file twice (once for stack markers, once for
    flows) and computed line numbers with text.count() per match — O(n) per
    match, O(n*m) per file. Both are gone: one read, one newline index,
    bisect for every lookup.
    """
    markers = defaultdict(list)
    solidity_versions = set()
    nfiles = 0

    sinks = defaultdict(list)
    sources = defaultdict(list)
    accounting = defaultdict(list)
    guards = defaultdict(list)
    source_functions = []      # value-OUT candidates with guard/CEI evidence
    in_functions = []          # value-IN candidates (share-inflation shape)
    path_candidates = []       # file-attributed exploit-path evidence

    for path, rel in _iter_source(root):
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        nfiles += 1
        # analysis runs on comment-stripped text: a comment is data, never
        # evidence (it can neither create a hit nor satisfy a guard check)
        text = _strip_comments(text)
        newlines = _line_index(text)

        # --- stack markers ---
        if _any_in(text, STACK_NEEDLES):
            for pat, name in STACK_MARKERS:
                if name == "solidity":
                    for m in pat.finditer(text):
                        v = re.search(r"(\d+\.\d+\.\d+)", m.group(1))
                        solidity_versions.add(v.group(1) if v else m.group(1))
                elif len(markers[name]) < 3:
                    if pat.search(text):
                        markers[name].append(rel)

        # --- call-site value shapes + text-level accounting/guards ---
        if _any_in(text, CALL_NEEDLES):
            for pat, name in CALLSITE_SINK_RES:
                for m in pat.finditer(text):
                    if len(sinks[name]) < 8:
                        sinks[name].append(f"{rel}:{_ln(newlines, m.start())}")
            for pat, name in CALLSITE_SOURCE_RES:
                for m in pat.finditer(text):
                    if len(sources[name]) < 8:
                        sources[name].append(f"{rel}:{_ln(newlines, m.start())}")
        if _any_in(text, ACCT_NEEDLES):
            for pat, name in ACCOUNTING_PATTERNS:
                for m in pat.finditer(text):
                    if len(accounting[name]) < 8:
                        accounting[name].append(f"{rel}:{_ln(newlines, m.start())}")
        if _any_in(text, GUARD_NEEDLES):
            for pat, name in GUARD_PATTERNS:
                for m in pat.finditer(text):
                    if len(guards[name]) < 8:
                        guards[name].append(f"{rel}:{_ln(newlines, m.start())}")

        # Extract a body only when it can produce a lead: the file mentions an
        # oracle/entropy source (any function may read it), or the function
        # moves value (guard / CEI / share-inflation analysis). Everything else
        # is classified by name and mods alone — no body walk. The substring
        # tests ARE the file-level prefilter: if the literal is absent no body
        # can match, so the three full-file regex scans disappear entirely and
        # the per-body rules below decide the actual verdict.
        has_oracle = _any_in(text, ORACLE_NEEDLES)
        has_entropy = _any_in(text, ENTROPY_NEEDLES)
        has_ts = _any_in(text, TS_NEEDLES)
        has_spot = _any_in(text, SPOT_NEEDLES)
        # Interprocedural CEI sender map: functions in THIS file whose body
        # performs the value call, plus the functions that call them. A call
        # site of a sender is the interaction even when .call{value} lives one
        # frame down (Bizness createLock -> _feeHandler). Gated on the needle:
        # no value call in the file => no senders => no walk. Both sets widen
        # `want` below — a caller's body is what the ordering check needs,
        # whatever its name says about value movement.
        senders, cei_callers = (_cei_participants(text)
                                if _any_in(text, EXT_VALUE_NEEDLES)
                                else (set(), set()))
        sender_re = (re.compile(r"\b(?:%s)\s*\(" %
                                "|".join(sorted(map(re.escape, senders))))
                     if senders else None)
        if has_oracle or has_entropy or has_ts or has_spot:
            want = lambda _n: True
        elif cei_callers:
            # every sender is its own caller (its header matches the call
            # pattern), so this set covers both — extract exactly the bodies
            # the ordering check needs, nothing else
            want = lambda _n: (_n in cei_callers or _value_moving(_n))
        else:
            want = _value_moving

        # --- per-function analysis ---
        for fname, fargs, fmods, body, start in _iter_functions(text, want):
            ln = _ln(newlines, start)
            loc = f"{rel}:{ln}"

            # classify sinks/sources from the parsed definition (name + mods)
            for m2 in SINK_NAME_RE.finditer(fname):
                sname = SINK_NAME_MAP[m2.group(1).lower()]
                if len(sinks[sname]) < 8:
                    sinks[sname].append(loc)
            if fname == "receive" and len(sinks["receive()"]) < 8:
                sinks["receive()"].append(loc)
            if len(sinks["external-payable"]) < 8 and re.search(r"\bpayable\b", fmods):
                sinks["external-payable"].append(loc)
            for m2 in SOURCE_NAME_RE.finditer(fname):
                sname = SOURCE_NAME_MAP[m2.group(1).lower()]
                if len(sources[sname]) < 8:
                    sources[sname].append(loc)

            if body is None:
                continue
            view = bool(re.search(r"\b(view|pure)\b", fmods))

            # Oracle reads count in ANY function, view or not: a view price()
            # is exactly what later settles value.
            if _oracle_unfreshed(body):
                path_candidates.append({
                    "path_type": "oracle-unfreshed", "severity_hint": "high",
                    "file": rel, "line": _ln(newlines, start),
                    "description": (f"`{fname}` reads round data with no staleness / "
                                    f"round-completeness / positivity check in its body. "
                                    f"Any value settled from this price can be settled "
                                    f"from a stale or invalid round."),
                    "exploit_question": (f"Who consumes `{fname}` and what stops a stale "
                                         f"or zero round from settling value?"),
                })

            # Spot-AMM pricing outside pool execution (runs before the view
            # cut: valuation getters are usually view).
            if _spot_price(fname, body):
                path_candidates.append({
                    "path_type": "spot-price-oracle", "severity_hint": "high",
                    "file": rel, "line": _ln(newlines, start),
                    "description": (f"`{fname}` reads DEX spot state (getReserves/slot0/"
                                    f"getAmountsOut) for a value decision outside a "
                                    f"pool-execution path — spot can be moved in the same "
                                    f"block unless a TWAP window or deviation bound "
                                    f"intervenes."),
                    "exploit_question": (f"What bounds the price `{fname}` uses — TWAP "
                                         f"window, deviation check, Chainlink fallback? "
                                         f"Can one block of spot movement change its "
                                         f"outcome?"),
                })

            if view:
                continue      # a view function cannot move value or write an outcome

            # Weak entropy counts in ANY state-writing function — an outcome
            # decided by a timestamp is not limited to value-moving names.
            if _weak_entropy(body):
                path_candidates.append({
                    "path_type": "weak-entropy", "severity_hint": "medium",
                    "file": rel, "line": _ln(newlines, start),
                    "description": (f"`{fname}` decides an outcome from block.timestamp / "
                                    f"prevrandao / blockhash rather than a commit-reveal or "
                                    f"verifiable source — grindable and influenceable."),
                    "exploit_question": (f"What does `{fname}`'s outcome unlock, and can an "
                                         f"actor grind or influence the entropy to win it?"),
                })

            is_out = bool(VALUE_OUT_RE.search(fname))
            is_in = bool(VALUE_IN_RE.search(fname))

            # CEI is name-independent: createLock/splitLock match no value
            # verb, yet an interaction that precedes the state write is a
            # reentrancy path regardless of what the function is called — and
            # the interaction may live one frame down in a same-file sender
            # (_feeHandler does the .call{value:} the caller then settles after).
            cei = _cei_state(body, sender_re, fargs)
            if cei == "violated":
                path_candidates.append({
                    "path_type": "cei-violation", "severity_hint": "high",
                    "file": rel, "line": _ln(newlines, start),
                    "description": (f"`{fname}` sends value before writing the state the "
                                    f"send should have settled (checks-effects-interactions "
                                    f"violated). A callee can re-enter on the old state."),
                    "exploit_question": (f"What does `{fname}` read that a re-entrant call "
                                         f"can change before the write lands?"),
                })

            if not (is_out or is_in):
                continue

            if is_out:
                guard = _has_guard(fmods, body)
                source_functions.append({
                    "file": rel, "line": _ln(newlines, start), "kind": fname,
                    "signature": re.sub(r"\s+", " ",
                                        f"function {fname}({fargs}) {fmods}").strip()[:100],
                    "modifiers": fmods.strip()[:80],
                    "guarded": guard or cei == "satisfied",
                    "controls": ([c for c, on in (("signature-guard", guard),
                                                  ("cei-ordering", cei == "satisfied"))
                                  if on]),
                    "cei": cei,
                })
            if is_in:
                in_functions.append({
                    "file": rel, "line": _ln(newlines, start), "kind": fname,
                    "signature": re.sub(r"\s+", " ",
                                        f"function {fname}({fargs}) {fmods}").strip()[:100],
                    "guarded": _has_guard(fmods, body),
                    "share_inflation": _share_inflation(body),
                })
            if is_in and _share_inflation(body):
                path_candidates.append({
                    "path_type": "share-inflation", "severity_hint": "high",
                    "file": rel, "line": _ln(newlines, start),
                    "description": (f"`{fname}` credits shares from a caller parameter through "
                                    f"a division, with no dust / dead-shares / zero-shares gate "
                                    f"in its body — the classic first-deposit inflation shape."),
                    "exploit_question": (f"Can `{fname}` be made to mint 0 shares for a victim "
                                         f"(donation/rounding), or mint shares not backed by "
                                         f"the assets it claims?"),
                })

    stack = {
        "source_files": nfiles,
        "solidity_versions": sorted(solidity_versions),
        "markers": dict(markers),
        "upgradeable": bool(markers.get("upgradeable/proxy")),
        "uses_delegatecall": bool(markers.get("delegatecall")),
        "token_standards": [s for s in ("erc20", "erc721") if markers.get(s)],
    }
    flows = {
        "sinks": dict(sinks),
        "sources": dict(sources),
        "accounting": dict(accounting),
        "guards": dict(guards),
        "source_functions": source_functions[:40],
        "unguarded_sources": [sf for sf in source_functions if not sf["guarded"]][:25],
        "in_functions": in_functions[:40],
        "path_candidates": path_candidates,
    }
    return stack, flows


def fingerprint_stack(root: Path) -> dict:
    """Compatibility wrapper — scan_target() does both passes in one read."""
    return scan_target(root)[0]


def map_value_flows(root: Path) -> dict:
    """Compatibility wrapper — scan_target() does both passes in one read."""
    return scan_target(root)[1]


def trace_exploit_paths(root: Path, flows: dict) -> list:
    """Candidate exploit paths: file-attributed evidence first, then file-level
    heuristics that cannot name a file (kept, but never counted as attribution)."""
    paths = list(flows.get("path_candidates", []))

    # unguarded sources = value can leave without an obvious gate or ordering
    for sf in flows.get("unguarded_sources", [])[:12]:
        paths.append({
            "path_type": "unguarded-source",
            "severity_hint": "high",
            "file": sf["file"], "line": sf["line"],
            "description": (f"Value-OUT function `{sf['kind']}` ({sf['signature'][:60]}) has no "
                            f"access-control/reentrancy/pause modifier in its signature and no "
                            f"provable CEI ordering. Trace whether a check exists in the body "
                            f"or a caller; if not, value leaves ungated."),
            "exploit_question": (f"Can `{sf['kind']}` be reached by an unintended caller, or with an "
                                 f"amount that exceeds what was deposited? What invariant stops "
                                 f"value-out > value-in here?"),
        })

    # file-level heuristics (no single file to blame yet)
    n_sink_kinds = len(flows.get("sinks", {}))
    n_source_kinds = len(flows.get("sources", {}))
    if n_source_kinds > n_sink_kinds:
        paths.append({
            "path_type": "source-sink-imbalance",
            "severity_hint": "medium",
            "file": None, "line": None,
            "description": (f"{n_source_kinds} distinct value-OUT kinds vs {n_sink_kinds} value-IN kinds. "
                            f"More exits than entries is normal, but each exit must be bounded by a "
                            f"matching entry or an invariant."),
            "exploit_question": "For each source, is there a bounded sink or invariant that caps it?",
        })
    if flows.get("accounting"):
        paths.append({
            "path_type": "accounting-manipulation",
            "severity_hint": "high",
            "file": None, "line": None,
            "description": ("Accounting state exists (balances/shares/lockedEther). The classic exploit: "
                            "an accounting value credited from a caller parameter or an oracle report "
                            "rather than a measured balance delta, enabling inflation/deflation of the "
                            "tracked value."),
            "exploit_question": ("Is any balance/share/locked amount set from msg.value, a function "
                                 "parameter, or an oracle report instead of a measured delta? Can it be "
                                 "inflated (first-deposit/share-inflation) or drained?"),
        })
    return paths


def _selftest() -> int:
    """Regression lock for the rules the benchmark cannot express.

    The benchmark proves recall on known-vuln fixtures; these assert the
    PRECISION side — the false-positive classes found on real code (Lido) that
    a Buggy/Fixed pair does not cover. Each case is a one-line invariant.
    """
    cases = []

    def case(name, got, want):
        cases.append((name, got, want))

    # a comment must never satisfy a check (the oracle fixture's Buggy.sol
    # literally comments `// no updatedAt / answeredInRound check`)
    suppressed = ("function price() external view returns (uint256) {"
                  " (, uint256 p, , , ) = o.latestRoundData(); return p; }"
                  " // no updatedAt / answeredInRound check")
    case("comment cannot satisfy oracle check",
         _oracle_unfreshed(_strip_comments(suppressed)), True)
    case("validated oracle is not a lead",
         _oracle_unfreshed(_strip_comments(
             "function price() view returns (uint256) {"
             " (, uint256 p, , uint256 u, ) = o.latestRoundData();"
             " require(u != 0 && block.timestamp - u <= 3600); return p; }")),
         False)
    case("zero-answer sanity check is not freshness (replay: edel-xstock)",
         _oracle_unfreshed(_strip_comments(
             "function getAssetPrice(address a) view returns (uint256) {"
             " uint256 price = feed.latestAnswer();"
             " if (price > 0) { return uint256(price); } return 0; }")),
         True)

    # spot-AMM pricing: valuation reads flag, pool execution does not
    case("valuation fn pricing from getAmountsOut is spot (replay: HoldSafe)",
         _spot_price("getTokenAmountFromUSDT",
                     "uint[] memory a = router.getAmountsOut(v, path);"),
         True)
    case("swap fn quoting reserves is pool execution, not a lead",
         _spot_price("swapExactTokensForTokens",
                     "(uint112 r0, uint112 r1, ) = pair.getReserves();"),
         False)
    case("price getter reading slot0 is spot",
         _spot_price("getPrice", "(, uint160 p, , , , , ) = pool.slot0();"),
         True)

    # timestamp: deadline is legitimate, grinding is not
    case("deadline branch is not entropy",
         _weak_entropy("function f() { if (block.timestamp >= EXP) revert(); }"),
         False)
    case("timestamp grind is entropy",
         _weak_entropy("function f() { if (block.timestamp % 7 == 0) w = s; }"),
         True)
    case("stored timestamp decides nothing",
         _weak_entropy("function f() { x = uint64(block.timestamp); }"),
         False)
    case("timestamp as call argument decides nothing",
         _weak_entropy("function f() { if (a) emit E(uint64(block.timestamp)); }"),
         False)

    # blockhash: integrity check vs randomness source
    case("blockhash integrity check is not entropy",
         _weak_entropy("function f() { if (blockHash == 0 || blockhash(n) != blockHash)"
                       " revert(); }"),
         False)
    case("reduced blockhash is entropy",
         _weak_entropy("function f() { w = uint(blockhash(n)) % players.length; }"),
         True)
    case("two-step blockhash grind is entropy (replay: ATMBlindBox)",
         _weak_entropy("function f() { bytes32 s = blockhash(n);"
                       " w = uint(s) % players.length; }"),
         True)
    case("stored-but-never-reduced entropy is not entropy",
         _weak_entropy("function f() { bytes32 s = blockhash(n);"
                       " if (s != expected) revert(); }"),
         False)

    # CEI ordering
    case("call before write violates CEI",
         _cei_state("uint a = bal[x]; (bool ok,) = msg.sender.call{value: a}(\"\");"
                    " bal[x] = 0;"),
         "violated")
    case("write before call satisfies CEI",
         _cei_state("uint a = bal[x]; bal[x] = 0;"
                    " (bool ok,) = msg.sender.call{value: a}(\"\");"),
         "satisfied")

    # interprocedural CEI: the value call lives one frame down in a same-file
    # sender (Bizness createLock -> _feeHandler -> .call{value:})
    _fee_re = re.compile(r"\b_feeHandler\s*\(")
    case("sender called before state write violates CEI",
         _cei_state("address[] memory w = new address[](2); w[0] = t;"
                    " _feeHandler(w); locks[id] = L();",
                    _fee_re),
         "violated")
    case("state write before sender call satisfies CEI",
         _cei_state("locks[id] = L(); _feeHandler(w);", _fee_re),
         "satisfied")
    case("no sender call and no direct call is n/a",
         _cei_state("locks[id] = L(); other(w);", _fee_re),
         "n/a")
    # a memory write is not an effect: it must not mask the real state write
    # that follows the interaction (three gates hid Bizness)
    case("memory write before call is not an effect",
         _cei_state("uint[] memory m; m[0] = 1;"
                    " (bool ok,) = msg.sender.call{value: 1}(\"\");"
                    " bal[x] = 0;"),
         "violated")
    case("memory-only writes leave CEI n/a",
         _cei_state("uint[] memory m; m[0] = 1;"
                    " (bool ok,) = msg.sender.call{value: 1}(\"\");"),
         "n/a")
    case("calldata write is not an effect either",
         _cei_state("uint[] calldata c; c[0] = 1; _feeHandler(c); bal[x] = 0;",
                    _fee_re),
         "violated")

    # share inflation
    case("ungated share mint is inflation",
         _share_inflation("uint m = totalShares == 0 ? a : a * totalShares /"
                          " address(this).balance; shares[msg.sender] += m;"),
         True)
    case("dead-shares gate kills inflation",
         _share_inflation("require(assets >= DEAD_SHARES); uint m = a * totalShares /"
                          " address(this).balance; shares[msg.sender] += m;"),
         False)

    # comment stripper preserves geometry (line numbers depend on it)
    for sample in ("function f() { /* c\nmulti */ uint x; } // t\n",
                   'string u = "https://x/y"; // c\n',
                   "function g() { string s = \"a//b\"; }",
                   "unterminated /* comment\nstill"):
        out = _strip_comments(sample)
        case("strip preserves length/newlines", (len(out), out.count("\n")),
             (len(sample), sample.count("\n")))

    # a value-OUT declaration (interface) classifies but has no body to analyse
    fns = list(_iter_functions("interface I { function withdraw(uint) external; }",
                               _value_moving))
    case("interface declaration yields no body",
         [(n, b) for n, _a, _m, b, _s in fns], [])

    # the parser's slow path: nested parens in the argument list
    fns = list(_iter_functions(
        "contract C { function f(uint a, function(uint) external cb)"
        " public returns (uint) { return a; } }", lambda _n: True))
    case("function-typed params parse",
         [(n, m.strip(), b) for n, _a, m, b, _s in fns],
         [("f", "public returns (uint)", "{ return a; }")])

    failed = [(n, g, w) for n, g, w in cases if g != w]
    for n, g, w in cases:
        mark = "ok " if g == w else "FAIL"
        print(f"  [{mark}] {n}" + ("" if g == w else f"  got={g!r} want={w!r}"))
    print(f"[fingerprint selftest] {len(cases) - len(failed)}/{len(cases)} passed")
    return 1 if failed else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fingerprint", description=__doc__)
    ap.add_argument("target", nargs="?", default=None)
    ap.add_argument("--engagement", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--selftest", action="store_true",
                    help="assert rule semantics (precision side) and exit")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()

    if not args.target:
        ap.error("target is required unless --selftest is given")

    root = Path(args.target).expanduser().resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    stack, flows = scan_target(root)
    exploit_paths = trace_exploit_paths(root, flows)

    out = {
        "target": str(root),
        "stack_fingerprint": stack,
        "value_flows": {
            "sinks": flows["sinks"], "sources": flows["sources"],
            "accounting": flows["accounting"], "guards": flows["guards"],
        },
        "unguarded_sources": flows["unguarded_sources"],
        "exploit_paths": exploit_paths,
    }
    out_path = Path(args.json) if args.json else (
        Path(args.engagement) / "fingerprint.json" if args.engagement else root / "fingerprint.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2) + "\n")

    attributed = sum(1 for p in exploit_paths if p.get("file"))
    print(f"[fingerprint] {stack['source_files']} source files | solc {stack['solidity_versions'] or '?'} | "
          f"upgradeable={stack['upgradeable']} delegatecall={stack['uses_delegatecall']}")
    print(f"[fingerprint] value SINKS (in):  {', '.join(flows['sinks'].keys()) or 'none'}")
    print(f"[fingerprint] value SOURCES(out): {', '.join(flows['sources'].keys()) or 'none'}")
    print(f"[fingerprint] accounting: {', '.join(flows['accounting'].keys()) or 'none'}")
    print(f"[fingerprint] {len(flows['unguarded_sources'])} value-OUT functions with no guard "
          f"and no CEI ordering")
    print(f"[fingerprint] {len(exploit_paths)} exploit-path hypotheses "
          f"({attributed} attributed to file:line):")
    for p in exploit_paths:
        where = f"{p['file']}:{p['line']}" if p.get("file") else "-"
        print(f"  [{p['severity_hint']}] {p['path_type']} @ {where}: {p['description'][:70]}")
    print(f"\n[fingerprint] wrote {out_path}")
    print("[fingerprint] feed these into the hunt: unguarded sources + parameter-fed accounting "
          "are where value leaks. The hunter attacks the exits first.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

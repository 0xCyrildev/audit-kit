#!/usr/bin/env python3
"""replay.py — incident replay: real historical hacks as end-to-end ground truth.

The benchmark proves detectors against synthetic Buggy/Fixed pairs. This
proves them against the real thing: DeFiHackLabs incidents where a contract
was actually exploited. For each incident we take the VULNERABLE contract's
verified source (not the exploit test — the code that lost the money), run
fingerprint over it, and ask one question: does the detector surface the
root-cause class that got exploited?

Ground truth is labelled in two tiers, both recorded with evidence:
  Tier A  knowledge/defihacklabs.md names the protocol as an example of a
          class (hand-identified, provenance = the doc's section).
  Tier B  keyword rules over the README incident description (deterministic,
          the matched keyword is stored on the label).

Only classes fingerprint can express count toward recall (EXPECTED has a
non-empty path list): oracle-manipulation, flashloan-economic, reentrancy-cei,
balance-desync, weak-entropy, share-inflation. Everything else is recorded
as out-of-scope — absence of a detector for that class is not a miss.

Subcommands (network only in fetch; run/score are offline and re-runnable):
  index   parse DeFiHackLabs -> incidents.json (cache)
  fetch   verified source via the keyless Etherscan MCP -> source cache
  run     scan every fetched+labelled incident, score, write results
  score   print the aggregate from an existing results file
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import fingerprint  # noqa: E402

LABS = Path(os.environ.get("DEFIHACKLABS", "/tmp/opencode/DefiHackLabs"))
CACHE = Path(os.environ.get("REPLAY_CACHE",
                            Path.home() / ".cache" / "audit-kit" / "replay"))
RESULTS = _HERE.parent.parent / "benchmark" / "replay-results.json"
MCP_URL = os.environ.get("ETHERSCAN_MCP", "https://mcp-keyless.etherscan.io/mcp")

# --- ground truth -----------------------------------------------------------

# class -> fingerprint path types that SHOULD appear if the detector catches
# it. Empty list = not expressible by fingerprint (recorded, never a miss).
EXPECTED = {
    "oracle-manipulation": ["oracle-unfreshed", "spot-price-oracle",
                            "accounting-manipulation"],
    "flashloan-economic": ["accounting-manipulation", "source-sink-imbalance"],
    "reentrancy-cei": ["cei-violation", "unguarded-source"],
    "balance-desync": ["accounting-manipulation", "source-sink-imbalance"],
    "weak-entropy": ["weak-entropy"],
    # accounting-manipulation is the sibling hypothesis fingerprint surfaces
    # for donation-driven share bugs (NestedFinance: payout = balanceOf /
    # totalShares, where balanceOf includes direct transfers) — the mint-time
    # share-inflation rule does not apply to that shape, but its exploit
    # question names share inflation explicitly.
    "share-inflation": ["share-inflation", "accounting-manipulation"],
    # out of fingerprint's scope (blindspot / other detectors cover these):
    "access-control": [], "slippage": [], "rounding": [],
    "signature-replay": [], "governance": [], "bridge": [],
    "proxy-init": [], "deflationary-token": [], "erc20-noncompliance": [],
    "arg-validation": [], "stale-data": [], "nft-logic": [],
}

# Tier A: protocols named as examples in knowledge/defihacklabs.md (section
# numbers are that doc's). Keys are normalized names.
TIER_A = {
    "cafny": ["oracle-manipulation"], "meshswap": ["oracle-manipulation"],
    "bitcat": ["oracle-manipulation"], "ambientcroswapdex": ["oracle-manipulation"],
    "makerdaoflipkeeper": ["flashloan-economic"], "tendril": ["flashloan-economic"],
    "x7finance": ["flashloan-economic"], "positionexchange": ["flashloan-economic"],
    "rootnftstaking": ["reentrancy-cei", "nft-logic"],
    "joeagent": ["reentrancy-cei"], "orb": ["reentrancy-cei"],
    "whale": ["balance-desync"], "unifund": ["balance-desync"],
    "cosmicsignaturegame": ["weak-entropy"],
    # non-expressible classes still get labelled (scope accounting):
    "orderfactory": ["access-control"], "routerdrain": ["access-control"],
    "squidroutermodule": ["access-control"],
    "flashprotocol": ["erc20-noncompliance", "slippage"],
    "fhtoken": ["deflationary-token"], "firebirdrouter": ["arg-validation"],
    "setprotocol": ["rounding"], "balancerv1bpool": ["rounding"],
    "argent": ["signature-replay"], "flashloopadapter": ["signature-replay"],
    "malt": ["signature-replay"],
    "x100senate": ["governance"], "yapeswap": ["governance"],
    "yamfinance": ["governance"],
    "aramid": ["bridge"], "sandboxoft": ["bridge"], "allbridgecctp": ["bridge"],
    "aztec": ["bridge"],
    "startale": ["proxy-init"], "enjincryptoitems": ["proxy-init"],
    "theredvillage": ["proxy-init"],
    "internettoken": ["nft-logic"], "notionalfinance": ["nft-logic"],
}

# Tier B: keyword rules over the README description (lowercased substring).
# Expressible classes keep tight keyword sets — a loose rule here inflates
# recall with labels the incident never had. Multi-label: every match counts.
KEYWORD_RULES = [
    ("oracle-manipulation", ["price manipulation", "oracle", "twap",
                             "spot price", "amm price", "price feed", "slot0",
                             "getreserves", "latestrounddata", "reference-price",
                             "price check", "price and accounting",
                             "stale price", "stale oracle"],
     ),
    ("flashloan-economic", ["flash-loan", "flash loan", "flashloan"]),
    ("reentrancy-cei", ["reentranc", "re-entranc", "checks-effects"]),
    ("share-inflation", ["share inflation", "inflate the payout",
                         "inflates the payout", "first-deposit", "first deposit",
                         "inflate newly", "inflation of shares"]),
    ("balance-desync", ["stored reserve", "desync", "bookkeep",
                        "accounting mismatch", "zeroes the stored",
                        "credited", "reserve so"]),
    ("weak-entropy", ["randomness", "predictable", "prevrandao", "blockhash",
                      "stale deadline", "entropy", "random seed", "as random"]),
    # out-of-scope keywords (scope accounting only):
    ("access-control", ["access control", "permissionless", "onlyowner",
                        "missing auth", "unprotected", "anyone can",
                        "no access", "missing caller", "without auth", "no auth"]),
    ("slippage", ["no minimum", "minimum output", "minout", "min out",
                  "slippage", "no output check"]),
    ("rounding", ["rounding", "precision", "truncat", "round-down", "round down"]),
    ("signature-replay", ["signature", "ecrecover", "replay", "nonce"]),
    ("governance", ["governance", "quorum", "voting", "senate"]),
    ("bridge", ["bridge", "cross-chain", "layerzero", "cctp", "attestation"]),
    ("proxy-init", ["proxy", "initializ", "upgrade", "reinitial", "delegatecall"]),
    ("deflationary-token", ["fee-on-transfer", "deflationary", "transfer tax"]),
    ("erc20-noncompliance", ["return value", "non-erc20", "returns false"]),
    ("arg-validation", ["not validated", "input validation", "without validation"]),
    ("stale-data", ["stale", "not refreshed", "missing ordering"]),
    ("nft-logic", ["nft", "erc721", "erc1155", "tokenid"]),
]

HOST_CHAIN = {
    "etherscan.io": 1, "www.etherscan.io": 1,
    "bscscan.com": 56, "www.bscscan.com": 56,
    "basescan.org": 8453, "arbiscan.io": 42160,
    "polygonscan.com": 137, "optimistic.etherscan.io": 10,
    "snowtrace.io": 43114, "snowscan.xyz": 43114,
    "blastscan.io": 81457, "seiscan.io": 1329,
}
_ADDR_RE = re.compile(r"0x[a-fA-F0-9]{40}")
_HOST_RE = re.compile(r"https?://([a-z0-9.-]+)")
_README_ITEM_RE = re.compile(
    r"^\[(\d{8}) ([^\]]+)\]\((?:[\w./-]*README\.md)?#([0-9a-z_-]+)\)")
_README_HDR_RE = re.compile(r"^### (\d{8}) ([^ -]+) - (.+)$")


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


# --- index ------------------------------------------------------------------

def _readme_descriptions(texts: list) -> dict:
    """normalized name -> [(date, description)], from list anchors + headers.

    Exp files live in YYYY-MM dirs while README dates are YYYYMMDD, so the
    join is name-keyed: same-month entry preferred when a protocol appears
    more than once. Recent incidents are listed in the main README; older
    ones link into past/YYYY/README.md, which carries the same entry format
    — both are indexed.
    """
    by_name = {}
    for text in texts:
        for line in text.splitlines():
            m = _README_ITEM_RE.match(line.strip())
            if m:
                date, name, anchor = m.groups()
                dm = re.match(r"^\d{8}-(.+?)---(.+)$", anchor)
                desc = dm.group(2).replace("-", " ") if dm else ""
                by_name.setdefault(_norm(name), []).append((date, desc))
        for line in text.splitlines():
            m = _README_HDR_RE.match(line.strip())
            if m:                  # exact prose beats the slugified anchor
                date, name, desc = m.groups()
                key = _norm(name)
                entries = by_name.setdefault(key, [])
                for i, (d, _old) in enumerate(entries):
                    if d == date:
                        entries[i] = (date, desc)
                        break
                else:
                    entries.append((date, desc))
    return by_name


def _exp_header(text: str) -> tuple:
    """First ~45 lines: vulnerable addresses (with chain) + unverifiable flag.

    An incident whose implementation was never verified (SynFutures: "impl
    0xc4f8... UNVERIFIED") has no source to score against — the flag keeps it
    out of the recall denominator instead of counting as a detector miss.
    A clean vulnerable line (address, no disclaimer) overrides the flag:
    ArcadiaFi lists a proxy and a separate `Vulnerable Contract Code` line.
    """
    head = "\n".join(text.splitlines()[:45])
    tainted_re = re.compile(r"unverified|not verified", re.I)
    chain = None
    for host in _HOST_RE.findall(head):
        if host in HOST_CHAIN:
            chain = HOST_CHAIN[host]
            break
    addrs, clean = [], False
    for line in head.splitlines():
        low = line.lower()
        if "vulnerable" not in low and "impl" not in low:
            continue
        found = _ADDR_RE.findall(line)
        if found and not tainted_re.search(line):
            clean = True
        for a in found:
            known = {x["addr"] for x in addrs}
            role = "impl" if ("impl" in low and a.lower() not in known) \
                else "vulnerable"
            addrs.append({"addr": a.lower(), "role": role})
    # dedupe, keep order
    seen, uniq = set(), []
    for e in addrs:
        if e["addr"] not in seen:
            seen.add(e["addr"])
            uniq.append(e)
    unverifiable = bool(tainted_re.search(head)) and not clean
    return uniq, chain, unverifiable


def cmd_index(args) -> int:
    if not LABS.is_dir():
        print(f"DeFiHackLabs not found at {LABS} (set DEFIHACKLABS=)",
              file=sys.stderr)
        return 2
    texts = [(LABS / "README.md").read_text(errors="replace")]
    texts += [p.read_text(errors="replace")
              for p in sorted(LABS.glob("past/*/README.md"))]
    descs = _readme_descriptions(texts)
    CACHE.mkdir(parents=True, exist_ok=True)

    incidents, stats = [], {"exp_files": 0, "readme_matched": 0,
                            "tier_a": 0, "tier_b": 0, "labelled": 0,
                            "expressible": 0, "with_addr": 0,
                            "unverifiable": 0}
    for exp in sorted((LABS / "src/test").glob("*/*_exp.sol")):
        stats["exp_files"] += 1
        name = exp.name[:-len("_exp.sol")]
        month = exp.parent.name                      # YYYY-MM
        date_key = month.replace("-", "")
        text = exp.read_text(errors="replace")

        entries = descs.get(_norm(name)) or []
        desc = None
        for d, v in entries:
            if d.startswith(date_key):          # same month as the exp dir
                desc = v
                break
        if desc is None and entries:
            desc = entries[0][1]
        matched = desc is not None
        stats["readme_matched"] += matched

        addrs, chain, unverif = _exp_header(text)

        labels = []
        for cls in TIER_A.get(_norm(name), []):
            labels.append({"cls": cls, "tier": "A",
                           "evidence": f"knowledge/defihacklabs.md example: {name}"})
            stats["tier_a"] += 1
        if desc:
            low = desc.lower()
            for rule in KEYWORD_RULES:
                cls, kws = rule[0], rule[1]
                for kw in kws:
                    if kw in low:
                        labels.append({"cls": cls, "tier": "B", "evidence": kw})
                        stats["tier_b"] += 1
                        break                       # one keyword per class
        # dedupe (cls, tier) pairs
        seen, uniq = set(), []
        for lb in labels:
            key = (lb["cls"], lb["tier"])
            if key not in seen:
                seen.add(key)
                uniq.append(lb)
        labels = uniq
        if labels:
            stats["labelled"] += 1
        expected = sorted({p for lb in labels
                           for p in EXPECTED.get(lb["cls"], [])})
        if expected:
            stats["expressible"] += 1
        if addrs:
            stats["with_addr"] += 1
        if unverif:
            stats["unverifiable"] += 1

        incidents.append({
            "id": f"{date_key}-{_norm(name)}",
            "date": date_key, "name": name,
            "exp": str(exp.relative_to(LABS)),
            "description": desc, "readme_matched": matched,
            "chain": chain, "addrs": addrs,
            "source_unverifiable": unverif,
            "labels": labels, "expected": expected,
        })

    out = CACHE / "incidents.json"
    out.write_text(json.dumps({"stats": stats, "incidents": incidents},
                              indent=2) + "\n")
    print(f"[replay index] {stats['exp_files']} exp files | "
          f"readme-matched {stats['readme_matched']} | labelled {stats['labelled']} "
          f"(tierA-labels {stats['tier_a']}, tierB-labels {stats['tier_b']}) | "
          f"expressible {stats['expressible']} | with address {stats['with_addr']} | "
          f"unverifiable source {stats['unverifiable']}")
    print(f"[replay index] wrote {out}")
    return 0


# --- fetch (keyless Etherscan MCP) -----------------------------------------

def _mcp_request(payload: dict, session: str | None = None) -> tuple:
    """POST one JSON-RPC message; return (session_id, response_dict|None)."""
    body = json.dumps(payload).encode()
    req = urllib.request.Request(MCP_URL, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        **({"mcp-session-id": session} if session else {}),
    })
    with urllib.request.urlopen(req, timeout=40) as resp:
        sid = resp.headers.get("mcp-session-id") or session
        raw = resp.read().decode(errors="replace")
    msg = None
    for line in raw.splitlines():
        if line.startswith("data:"):
            try:
                cand = json.loads(line[5:].strip())
                if "id" in cand:          # response, not a notification
                    msg = cand
            except json.JSONDecodeError:
                pass
    if msg is None and raw.strip().startswith("{"):
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            pass
    return sid, msg


def _mcp_session() -> str:
    sid, msg = _mcp_request({
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                   "clientInfo": {"name": "audit-kit-replay", "version": "1.0"}},
    })
    if not sid:
        raise RuntimeError("MCP initialize returned no session id")
    _mcp_request({"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
    return sid


def _get_source(sid: str, addr: str, chain: int, rid: int) -> dict | None:
    _, msg = _mcp_request({
        "jsonrpc": "2.0", "id": rid, "method": "tools/call",
        "params": {"name": "get_contract_source",
                   "arguments": {"address": addr, "chainid": str(chain)}},
    }, sid)
    if not msg or "result" not in msg:
        return None
    content = msg["result"].get("content") or []
    text = next((c.get("text") for c in content if c.get("type") == "text"), None)
    if not text:
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    env = payload.get("data", payload) if isinstance(payload, dict) else None
    if not isinstance(env, dict):
        return None
    result = env.get("result")
    if env.get("status") != "1" or not isinstance(result, list) or not result:
        return None
    return result[0]


def _src_raw(entry: dict) -> str:
    return (entry.get("SourceCode") or "").strip()


def _sourcify_sources(addr: str, chain: int) -> dict | None:
    """Verified source from Sourcify (no key, no shared rate cap)."""
    url = (f"https://sourcify.dev/server/v2/contract/{chain}/{addr}"
           f"?fields=sources")
    req = urllib.request.Request(url, headers={
        "User-Agent": "audit-kit-replay/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
    except (urllib.error.URLError, OSError, json.JSONDecodeError):
        return None
    srcs = data.get("sources") or {}
    if not srcs:
        return None
    name = Path(next(iter(srcs))).stem if len(srcs) == 1 else "MultiFile"
    # wrap as Etherscan-shaped multi-file so _materialize has one code path
    return {"SourceCode": json.dumps({"sources": srcs}),
            "ContractName": name, "_provider": "sourcify"}


def cmd_fetch(args) -> int:
    inc_file = CACHE / "incidents.json"
    if not inc_file.is_file():
        print("run `replay index` first", file=sys.stderr)
        return 2
    data = json.loads(inc_file.read_text())
    todo = [i for i in data["incidents"]
            if i["addrs"] and i["labels"]
            and not i.get("source_unverifiable")
            and (i["expected"] or not args.expressible_only)]
    # Tier A (hand-labelled) first, then expressible, then the rest
    todo.sort(key=lambda i: (not any(lb["tier"] == "A" for lb in i["labels"]),
                             not i["expected"], i["id"]))

    src_root = CACHE / "src"
    src_root.mkdir(parents=True, exist_ok=True)
    sid = None                     # lazy: only needed for the MCP fallback
    fetched = cached = failed = pending = 0
    rid = 10
    for inc in todo:
        if args.limit and fetched >= args.limit:
            break
        base_chain = inc["chain"] or 1
        # vulnerable address first, then implementation (the exploited code)
        addrs = sorted(inc["addrs"],
                       key=lambda e: 0 if e["role"] == "vulnerable" else 1)
        got_one = False
        for entry in addrs:
            dest = src_root / inc["id"]
            marker = dest / f".{entry['addr']}.{base_chain}.ok"
            if marker.is_file():
                cached += 1
                got_one = True
                continue
            chains = [base_chain] if inc["chain"] else [1, 56]
            raw = None
            used = None
            for ch in chains:
                raw = _sourcify_sources(entry["addr"], ch)
                if raw:
                    used = ch
                    break
                time.sleep(args.delay)
            if raw is None:
                # Etherscan keyless MCP fallback — shared 12h cap may be
                # exhausted (429); a later `replay fetch` fills these in
                # because the marker only appears on success.
                if sid is None:
                    try:
                        sid = _mcp_session()
                    except (RuntimeError, OSError, urllib.error.URLError):
                        sid = None
                if sid:
                    for ch in chains:
                        rid += 1
                        try:
                            cand = _get_source(sid, entry["addr"], ch, rid)
                        except (urllib.error.URLError, OSError, RuntimeError):
                            cand = None
                        if cand and _src_raw(cand):
                            cand["_provider"] = "etherscan-mcp"
                            raw, used = cand, ch
                            break
                        time.sleep(args.delay)
            if raw is None:
                pending += 1
                continue
            dest.mkdir(parents=True, exist_ok=True)
            (dest / f"{entry['addr']}.{used}.json").write_text(
                json.dumps(raw, indent=1))
            marker.write_text(f"{used} {raw.get('_provider', '?')}\n")
            fetched += 1
            got_one = True
            # proxy -> also fetch the implementation (the exploited code)
            impl = (raw.get("Implementation") or "").strip()
            if (raw.get("Proxy") == "1" and _ADDR_RE.fullmatch(impl)
                    and impl.lower() != entry["addr"]):
                ient = _sourcify_sources(impl.lower(), used)
                if ient is None and sid:
                    try:
                        ient = _get_source(sid, impl.lower(), used, rid + 1)
                        rid += 1
                    except (urllib.error.URLError, OSError, RuntimeError):
                        ient = None
                if ient and _src_raw(ient):
                    (dest / f"{impl.lower()}.{used}.json").write_text(
                        json.dumps(ient, indent=1))
            time.sleep(args.delay)
            # no break: a header can list a proxy AND a separate
            # `Vulnerable Contract Code` address (ArcadiaFi) — the first
            # verified source may be the proxy skeleton, not the code
        if not got_one:
            failed += 1
    print(f"[replay fetch] fetched {fetched} | already cached {cached} | "
          f"pending (not on Sourcify, Etherscan cap) {pending} | "
          f"incidents with no source {failed} -> {src_root}")
    if pending:
        print("[replay fetch] re-run `replay fetch` later: the Etherscan "
              "keyless cap resets every 12h and markers make this incremental")
    return 0


# --- run (offline) ----------------------------------------------------------

def _materialize(inc_id: str) -> Path | None:
    """Write every cached raw source for an incident into a scan dir."""
    raw_dir = CACHE / "src" / inc_id
    if not raw_dir.is_dir():
        return None
    out = CACHE / "scan" / inc_id
    wrote = False
    for raw in sorted(raw_dir.glob("*.json")):
        if raw.name.startswith("."):
            continue
        try:
            entry = json.loads(raw.read_text())
        except json.JSONDecodeError:
            continue
        src = _src_raw(entry)
        if not src:
            continue
        name = entry.get("ContractName") or "Contract"
        out.mkdir(parents=True, exist_ok=True)
        if src.startswith("{{") or (src.startswith("{") and src.endswith("}")):
            inner = src[1:-1] if src.startswith("{{") else src
            try:
                j = json.loads(inner)
                sources = j.get("sources") or {}
                for path, meta in sources.items():
                    safe = path.replace("..", "_").lstrip("/")
                    f = out / safe
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_text(meta.get("content", ""))
                    wrote = True
            except (json.JSONDecodeError, AttributeError):
                (out / f"{name}.sol").write_text(src)
                wrote = True
        else:
            (out / f"{name}.sol").write_text(src)
            wrote = True
    return out if wrote else None


def _named_functions(desc: str, src_dir: Path) -> list:
    """Identifiers from the description that exist as functions in the source."""
    if not desc:
        return []
    cands = set(re.findall(r"\b[a-z][a-z0-9]*(?:[A-Z][a-z0-9]+)+\b", desc))
    cands |= {m.rstrip("(") for m in re.findall(r"\b([a-zA-Z_]\w*)\(", desc)}
    found = set()
    for f in src_dir.rglob("*.sol"):
        try:
            text = fingerprint._strip_comments(f.read_text(errors="replace"))
        except OSError:
            continue
        for fname, _a, _m, _b, _s in fingerprint._iter_functions(text):
            if fname in cands:
                found.add(fname)
    return sorted(found)


def cmd_run(args) -> int:
    inc_file = CACHE / "incidents.json"
    if not inc_file.is_file():
        print("run `replay index` first", file=sys.stderr)
        return 2
    data = json.loads(inc_file.read_text())
    results, stats = [], {"in_scope": 0, "unfetched": 0, "empty_source": 0,
                          "unverifiable": 0, "scanned": 0, "hit": 0,
                          "hit_attributed": 0, "concordant": 0,
                          "concordance_na": 0, "out_of_scope": 0}
    per_class = {}

    for inc in data["incidents"]:
        if not inc["expected"]:
            stats["out_of_scope"] += 1
            continue
        stats["in_scope"] += 1
        if inc.get("source_unverifiable"):
            stats["unverifiable"] += 1   # no code exists to score against
            continue
        src_dir = _materialize(inc["id"])
        if src_dir is None:
            stats["unfetched"] += 1
            continue
        stack, flows = fingerprint.scan_target(src_dir)
        if not stack.get("source_files"):
            stats["empty_source"] += 1
            continue
        paths = fingerprint.trace_exploit_paths(src_dir, flows)
        types = [p["path_type"] for p in paths]
        expected = set(inc["expected"])
        hit_types = sorted(expected & set(types))
        attributed = sorted({p["path_type"] for p in paths
                             if p["path_type"] in expected and p.get("file")})
        hit = bool(hit_types)
        hit_attr = bool(attributed)

        named = _named_functions(inc["description"], src_dir)
        if named:
            conc = any(p["path_type"] in expected
                       and any(fn in p.get("description", "") for fn in named)
                       for p in paths)
        else:
            conc = None

        stats["scanned"] += 1
        stats["hit"] += hit
        stats["hit_attributed"] += hit_attr
        if conc is True:
            stats["concordant"] += 1
        elif conc is None:
            stats["concordance_na"] += 1

        for lb in inc["labels"]:
            cls = lb["cls"]
            if not EXPECTED.get(cls):
                continue
            pc = per_class.setdefault(cls, {"n": 0, "hit": 0})
            pc["n"] += 1
            pc["hit"] += bool(expected & set(types) & set(EXPECTED[cls]))

        results.append({
            "id": inc["id"], "name": inc["name"], "exp": inc["exp"],
            "labels": [lb["cls"] for lb in inc["labels"]],
            "tiers": sorted({lb["tier"] for lb in inc["labels"]}),
            "expected": sorted(expected),
            "emitted": sorted(set(types)),
            "hit_types": hit_types, "attributed_types": attributed,
            "hit": hit, "hit_attributed": hit_attr,
            "named_functions": named, "concordant": conc,
            "source_files": stack.get("source_files"),
            "description": (inc["description"] or "")[:240],
        })
        if args.limit and stats["scanned"] >= args.limit:
            break

    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    out = {"generated_by": "replay.py run",
           "lab": str(LABS), "stats": stats, "per_class": per_class,
           "results": results}
    RESULTS.write_text(json.dumps(out, indent=2) + "\n")

    n = stats["scanned"]
    print(f"[replay run] in-scope {stats['in_scope']} | unverifiable-source "
          f"{stats['unverifiable']} | unfetched {stats['unfetched']} | "
          f"empty {stats['empty_source']} | scanned {n}")
    if n:
        print(f"[replay run] class-level recall   {stats['hit']}/{n} = "
              f"{100 * stats['hit'] // n}%")
        print(f"[replay run] attributed recall     {stats['hit_attributed']}/{n} = "
              f"{100 * stats['hit_attributed'] // n}%  (file:line evidence)")
        if n - stats["concordance_na"]:
            cden = n - stats["concordance_na"]
            print(f"[replay run] named-function concordance {stats['concordant']}/{cden} "
                  f"(of {stats['concordance_na']} with no function named in the "
                  f"description)")
    for cls, pc in sorted(per_class.items()):
        print(f"    {cls:24s} {pc['hit']}/{pc['n']}")
    print(f"[replay run] wrote {RESULTS}")
    print("[replay run] caveat: accounting-manipulation / source-sink-imbalance "
          "are file-level paths — the attributed column is the strict number.")
    return 0


def cmd_score(args) -> int:
    path = Path(args.results) if args.results else RESULTS
    if not path.is_file():
        print(f"no results at {path} (run `replay run`)", file=sys.stderr)
        return 2
    data = json.loads(path.read_text())
    stats, per_class = data["stats"], data["per_class"]
    n = stats["scanned"]
    print(f"funnel: exp {data.get('stats', {}).get('in_scope', '?')} in-scope -> "
          f"unfetched {stats['unfetched']} -> scanned {n}")
    if n:
        print(f"class-level recall {stats['hit']}/{n} | attributed "
              f"{stats['hit_attributed']}/{n}")
    for cls, pc in sorted(per_class.items()):
        print(f"  {cls:24s} {pc['hit']}/{pc['n']}")
    misses = [r for r in data["results"] if not r["hit"]]
    if misses:
        print(f"misses ({len(misses)}): " +
              ", ".join(f"{m['name']}[{'+'.join(m['labels'])}]" for m in misses[:12]))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="replay", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("index", help="parse DeFiHackLabs -> incidents.json")
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("fetch", help="fetch verified vulnerable sources (network)")
    p.add_argument("--limit", type=int, default=0, help="max incidents to fetch")
    p.add_argument("--delay", type=float, default=0.4,
                   help="seconds between MCP calls")
    p.add_argument("--all", dest="expressible_only", action="store_false",
                   default=True, help="fetch every labelled incident, not just "
                                      "expressible ones")
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("run", help="scan fetched incidents and score (offline)")
    p.add_argument("--limit", type=int, default=0, help="max incidents to scan")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("score", help="print aggregate from results file")
    p.add_argument("--results", default=None)
    p.set_defaults(func=cmd_score)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

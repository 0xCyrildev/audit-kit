#!/usr/bin/env python3
"""harpe_evaluate - evaluate harpe-scout targets and choose the best ones to hunt.

Scores every target on four dimensions that together estimate *expected hunting
value per hour*:

  VALUE         what is at stake if a bug is found (TVL, payable platform)
  ACCESS        can we actually audit + attack it (GitHub repo, live submit URL)
  OPPORTUNITY   likelihood of a real bug (code complexity, freshness, unaudited)
  FIT           alignment with our high-yield blindspot categories (DeFi classes
                that DeFiHackLabs + the research corpus show repeat under)

ACCESS is treated as a prerequisite gate, not just a bonus: a target with no
readable code and no live surface is not worth a hunting hour no matter its TVL.

Reads a harpe-scout export (targets.json, produced by scraping the dashboard or
`/export`). Ranks, filters, and emits a top-N list with per-target reasoning.

Usage:
    python3 bin/harpe_evaluate.py <targets.json> [--top N] [--platform immunefi|self-hosted]
                                  [--min-tvl DOLLARS] [--need-code] [--json out.json]
                                  [--report out.md]

Data source (no API — browser session):
    The dashboard table and /export are fetched with the logged-in session.
    See engagements/harpe-scout/ for the captured targets.json.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# High-yield DeFi categories (from DeFiHackLabs 955 incidents + the research
# corpus). A target whose name/category matches these is more likely to contain
# a repeatable root-cause class our toolchain is built to find.
HIGH_YIELD_PATTERNS = [
    (r"bridge|cross.?chain|wormhole|layerzero|stargate|across|synapse", "bridge",
     "bridges are the single most-exploited DeFi class (replay, mint/burn, validator)"),
    (r"lend|loan|credit|aave|compound|morpho|fluid|euler|kiraswap|stream", "lending",
     "lending: liquidation, interest-rate, oracle, bad-debt classes"),
    (r"amm|swap|dex|uniswap|pancake|sushiswap|camelot|velodrome|balancer|trainer|raydium|orca", "dex/amm",
     "DEX/AMM: slippage, rounding, fee-on-transfer, oracle manipulation"),
    (r"restak|lst|liquid.?stak|steth|reth|lido|rocket|swell|pstake|marinade|jito|bifrost", "restaking/LST",
     "restaking/LST: share-price manipulation, withdrawal-accounting, slashing"),
    (r"perp|future|derivativ|option|synthetix|gmx|dydx|vertex|prologue|hyperliquid", "perp/derivatives",
     "perps/derivatives: funding, liquidation, price-feed manipulation"),
    (r"vault|yield|earN|strategy|beefy|vaults|meta", "vault/yield",
     "vaults/yield: share-inflation, first-deposit, withdrawal-ordering"),
    (r"oracle|price|feed|pyth|chainlink|band|switchboard", "oracle",
     "oracle-dependent: staleness, manipulation, deviation"),
    (r"stable|usd|cdp|dai|frax|lusd|gho|usk", "stablecoin/CDP",
     "stablecoins/CDP: depeg, mint/burn, collateral-accounting"),
    (r"nft|collection|marketplace|opensea|blur|looks|rare", "nft",
     "NFT: royalty bypass, mint, approval, reveal"),
    (r"stake|staking|validator|delegat", "staking",
     "staking: reward-accounting, undelegate, slashing"),
    (r"governance|vote|dao|timelock|snapshot", "governance",
     "governance: flash-loan vote, quorum, timelock bypass"),
]

# Category complexity weight (DefiLlama category field).
CATEGORY_WEIGHT = {
    "smart_contract": 1.0,          # pure contract surface = highest bug density
    "blockchain_dlt": 0.7,          # protocol/chain level
    "websites_and_applications": 0.4,  # front-end heavy
    "assets": 0.5,                  # token/asset (default bucket)
}


def tvl_to_num(s: str) -> int:
    if not s or s in ("—", "", "None"):
        return 0
    m = re.match(r"\$?([\d,.]+)\s*([KMBT]?)", s.strip())
    if not m:
        return 0
    try:
        v = float(m.group(1).replace(",", ""))
    except ValueError:
        return 0
    return int(v * {"": 1, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}[m.group(2)])


def match_high_yield(name: str, category: str):
    hay = f"{name} {category}".lower()
    for pat, cls, why in HIGH_YIELD_PATTERNS:
        if re.search(pat, hay):
            return cls, why
    return None, None


# Time-boxed competition markers (audit comps / attackathons / IOPs). These are
# still payable but the window is bounded and duplicate-findings risk is higher,
# so they are down-ranked modestly against always-open bounties.
COMPETITION_RE = re.compile(
    r"audit comp|attackathon|\biop\b|bug bounty comp|mitigation audit|audit competition",
    re.I,
)


def score_target(r: dict) -> dict:
    """Score a target 0-100 on four discriminating dimensions.

    The best target to hunt = payable bounty + readable code + high bug surface
    + an open window. TVL is a secondary signal (immunefi bounties carry no TVL
    in the export but are major protocols by name).
    """
    tvl = tvl_to_num(r.get("tvl", ""))
    platform = (r.get("platform") or "").lower()
    gh_ok = (r.get("gh_ok") or "").lower() == "yes"
    submit = bool(r.get("submit_url"))
    category = r.get("chains") or ""
    name = r.get("name") or ""
    payable = platform == "immunefi"
    is_comp = bool(COMPETITION_RE.search(name))

    # --- PAYABILITY (0-30): is a finding worth money, and is the window open? ---
    pay = 0.0
    if payable:
        pay = 30.0 if not is_comp else 24.0   # open bounty > time-boxed comp
    elif tvl > 0:
        import math
        pay = min(16.0, 3.0 * math.log10(max(tvl, 1)) - 3.0)  # self-hosted, value-backed
    elif submit:
        pay = 8.0  # self-hosted with a live surface, no stated TVL
    pay = round(pay, 1)

    # --- ACCESS (0-25): can we actually audit it? GH OK is the hard prerequisite. ---
    access = 0.0
    if gh_ok:
        access = 25.0                 # readable code = you can hunt it
    elif submit:
        access = 14.0                 # live surface only = black-box, harder
    access = round(access, 1)

    # --- SURFACE (0-30): how much bug-bearing code is there to read? ---
    surface = 0.0
    best_cat_w = 0.0
    for cat in re.split(r"[,]", category):
        for key, w in CATEGORY_WEIGHT.items():
            if key in cat.strip():
                best_cat_w = max(best_cat_w, w)
    surface += best_cat_w * 18.0                      # smart_contract ~18, websites ~7
    hy_class, hy_why = match_high_yield(name, category)
    if hy_class:
        surface += 12.0                               # high-yield DeFi class bonus
    surface = round(min(30.0, surface), 1)

    total = round(pay + access + surface, 1)

    # Gate: no readable code AND no live surface => not worth a hunting hour.
    gated = (not gh_ok) and (not submit)

    reasons = []
    if payable and not is_comp:
        reasons.append("open immunefi bounty (payable, always-open)")
    elif payable and is_comp:
        reasons.append("immunefi audit competition (payable, time-boxed — duplicate risk)")
    if gh_ok:
        reasons.append("code readable (GH OK)")
    if submit:
        reasons.append("live target (submit URL)")
    if tvl > 0:
        reasons.append(f"TVL {r.get('tvl')}")
    if hy_class:
        reasons.append(f"high-yield class: {hy_class} — {hy_why}")
    if best_cat_w >= 0.9:
        reasons.append("smart-contract surface (highest bug density)")
    if gated:
        reasons.append("GATED: no readable code and no live surface")

    return {
        "name": name,
        "slug": r.get("slug"),
        "platform": platform,
        "tvl": r.get("tvl"),
        "tvl_num": tvl,
        "category": category,
        "gh_ok": gh_ok,
        "submit_url": r.get("submit_url"),
        "pushed": r.get("pushed"),
        "is_competition": is_comp,
        "scores": {"payability": pay, "access": access, "surface": surface, "total": total},
        "high_yield_class": hy_class,
        "gated": gated,
        "reasons": reasons,
    }


def evaluate(rows: list, top: int, platform: str, min_tvl: int, need_code: bool) -> list:
    scored = [score_target(r) for r in rows]
    # filters
    if platform:
        scored = [s for s in scored if s["platform"] == platform.lower()]
    if min_tvl:
        scored = [s for s in scored if s["tvl_num"] >= min_tvl]
    if need_code:
        scored = [s for s in scored if s["gh_ok"] or s["submit_url"]]
    # gate out no-access targets unless everything is gated
    ungated = [s for s in scored if not s["gated"]]
    pool = ungated if ungated else scored
    pool.sort(key=lambda s: -s["scores"]["total"])
    return pool[:top]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="harpe_evaluate", description=__doc__)
    ap.add_argument("targets_json", help="path to targets.json (harpe-scout scrape)")
    ap.add_argument("--top", type=int, default=25, help="how many top targets to keep")
    ap.add_argument("--platform", default=None, choices=[None, "immunefi", "self-hosted"])
    ap.add_argument("--min-tvl", type=int, default=0, help="minimum TVL in dollars")
    ap.add_argument("--need-code", action="store_true",
                    help="only targets with a readable repo or live surface")
    ap.add_argument("--json", default=None, help="write ranked JSON here")
    ap.add_argument("--report", default=None, help="write a markdown report here")
    args = ap.parse_args(argv)

    rows = json.loads(Path(args.targets_json).read_text())
    ranked = evaluate(rows, args.top, args.platform, args.min_tvl, args.need_code)

    # console summary
    print(f"evaluated {len(rows)} targets -> top {len(ranked)}\n")
    print(f"{'#':<3} {'SCORE':<6} {'NAME':<34} {'PLATFORM':<12} {'TVL':<8} {'CLASS':<14}")
    print("-" * 90)
    for i, s in enumerate(ranked, 1):
        print(f"{i:<3} {s['scores']['total']:<6} {s['name'][:32]:<34} {s['platform']:<12} "
              f"{(s['tvl'] or '—'):<8} {(s['high_yield_class'] or '—'):<14}")

    if args.json:
        Path(args.json).write_text(json.dumps(ranked, indent=2) + "\n")
        print(f"\nranked JSON -> {args.json}")

    if args.report:
        lines = ["# Harpe Scout — top targets to hunt\n"]
        lines.append(f"_Evaluated {len(rows)} targets; showing top {len(ranked)}. "
                     f"Score = payability + access + surface (see harpe_evaluate.py). "
                     f"Best target = payable bounty + readable code + high bug surface "
                     f"+ open window._\n")
        for i, s in enumerate(ranked, 1):
            sc = s["scores"]
            lines.append(f"## {i}. {s['name']} — {sc['total']}")
            lines.append(f"- platform: {s['platform']} | TVL: {s['tvl'] or '—'} | "
                         f"category: {s['category'] or '—'} | "
                         f"{'competition' if s['is_competition'] else 'open program'}")
            lines.append(f"- scores: payability={sc['payability']} access={sc['access']} "
                         f"surface={sc['surface']}")
            if s["submit_url"]:
                lines.append(f"- live target: {s['submit_url']}")
            if s["slug"]:
                lines.append(f"- harpe slug: /program/{s['slug']}")
            lines.append(f"- why: {'; '.join(s['reasons'])}")
            lines.append("")
        Path(args.report).write_text("\n".join(lines) + "\n")
        print(f"report -> {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
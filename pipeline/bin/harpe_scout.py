#!/usr/bin/env python3
"""harpe_scout - select hunt targets from https://harpe-scout.pxxl.pro

Usage:
    python3 bin/harpe_scout.py --list [--min-score N] [--stack solidity|move|solana-rust|web2]
    python3 bin/harpe_scout.py --pick <target-id> [--out engagements/<name>]

Requires credentials for https://harpe-scout.pxxl.pro, supplied via:
    HARPE_USER / HARPE_PASS   (env), or
    ~/.harpe-scout-credentials  (JSON: {"user":..., "pass":...})

The scout source is read-only: it surfaces candidate targets (scope, bounties,
stack hints, last activity). It does not authorize any testing — scope is
authoritative and is confirmed against each target's own SECURITY/bug-bounty
docs before a hunt starts.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

HOME = Path.home()
CRED_PATH = HOME / ".harpe-scout-credentials"
BASE = "https://harpe-scout.pxxl.pro"


def _credentials():
    user = os.environ.get("HARPE_USER")
    pwd = os.environ.get("HARPE_PASS")
    if user and pwd:
        return user, pwd
    if CRED_PATH.is_file():
        try:
            data = json.loads(CRED_PATH.read_text())
            return data.get("user"), data.get("pass")
        except (json.JSONDecodeError, OSError):
            pass
    # interactive fallback (never hardcode)
    user = input("harpe-scout username: ").strip()
    pwd = getpass.getpass("harpe-scout password: ").strip()
    return user or None, pwd or None


def _get(path, creds):
    url = f"{BASE}{path}"
    req = Request(url)
    if creds and creds[0]:
        import base64
        token = base64.b64encode(f"{creds[0]}:{creds[1]}".encode()).decode()
        req.add_header("Authorization", f"Basic {token}")
    try:
        with urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except HTTPError as e:
        print(f"harpe-scout {path}: HTTP {e.code} {e.reason}", file=sys.stderr)
        return None
    except URLError as e:
        print(f"harpe-scout {path}: {e.reason}", file=sys.stderr)
        return None


def _list_targets(creds, min_score, stack):
    data = _get("/api/targets", creds)
    if data is None:
        return 2
    targets = data if isinstance(data, list) else data.get("targets", [])
    rows = []
    for t in targets:
        score = int(t.get("score", t.get("bounty_score", 0) or 0))
        if score < min_score:
            continue
        tstack = (t.get("stack") or t.get("language") or "web2").lower()
        if stack and tstack != stack.lower():
            continue
        rows.append(
            {
                "id": t.get("id") or t.get("target_id"),
                "name": t.get("name") or t.get("slug") or t.get("id"),
                "stack": tstack,
                "score": score,
                "bounty": t.get("bounty", t.get("max_bounty", "")),
                "scope": t.get("scope", ""),
                "updated": t.get("updated_at", t.get("last_activity", "")),
            }
        )
    rows.sort(key=lambda r: (-r["score"], r["name"]))
    if not rows:
        print("no targets match the filters")
        return 0
    print(f"{'ID':<8} {'NAME':<34} {'STACK':<14} {'SCORE':<6} BOUNTY  SCOPE  UPDATED")
    print("-" * 110)
    for r in rows:
        print(
            f"{str(r['id'])[:8]:<8} {str(r['name'])[:32]:<34} {r['stack']:<14} "
            f"{r['score']:<6} {str(r['bounty'])[:28]:<28} {str(r['scope'])[:20]:<20} {r['updated']}"
        )
    return 0


def _pick(target_id, creds, out):
    data = _get(f"/api/targets/{target_id}", creds)
    if data is None:
        return 2
    name = data.get("name") or data.get("slug") or target_id
    dest = Path(out or f"engagements/harpe-{name}").expanduser()
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "target.json").write_text(json.dumps(data, indent=2) + "\n")
    (dest / "SOURCE.txt").write_text(
        f"Target selected from harpe-scout ({BASE})\n"
        f"Target id: {target_id}\n"
        f"Name: {name}\n"
        f"Scope: {data.get('scope', '')}\n"
        f"Stack: {data.get('stack', data.get('language', 'unknown'))}\n"
        f"\nIMPORTANT: scope is authoritative. Confirm against the target's own\n"
        f"SECURITY.md / bug-bounty docs before testing. A hostname is not scope.\n"
    )
    print(f"target staged at {dest}")
    print("next: audit plan <target-dir>   (route + stack detection)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="harpe_scout", description=__doc__)
    ap.add_argument("--list", action="store_true", help="list scout targets")
    ap.add_argument("--pick", metavar="TARGET_ID", help="stage one target into engagements/")
    ap.add_argument("--out", default=None, help="destination dir for --pick")
    ap.add_argument("--min-score", type=int, default=0, help="minimum scout score")
    ap.add_argument(
        "--stack",
        default=None,
        help="filter stack: solidity, move, solana-rust, rust, go, web2",
    )
    args = ap.parse_args(argv)
    creds = _credentials()
    if args.pick:
        return _pick(args.pick, creds, args.out)
    return _list_targets(creds, args.min_score, args.stack)


if __name__ == "__main__":
    raise SystemExit(main())

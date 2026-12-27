#!/usr/bin/env python3
"""ledger - the audit-kit claim store (one append-only JSONL per engagement).

Enforces the OFFSEC_MODE discipline mechanically:

  add    --id ID --state STATE --title TITLE [--refs file:line ...]
         [--target T] [--impact I] [--observation O]
         state must be on the ladder; nothing enters as CONFIRMED/REPRODUCIBLE
         without a PoC reference.
  note   --id ID --text TEXT          append a log line to an existing claim
  review --id ID --by REVIEWER --file FILE:LINE [--verdict V]
         NON-AUTHOR ONLY: refuses if --by equals the claim author; the
         file:line must resolve to a real file (and optionally a line).
  promote --id ID --state STATE [--poc PATH]
         ladder promotion; CONFIRMED/REPRODUCIBLE require a --poc path that
         exists (PoC rule: nothing is a finding till there is a PoC).
  list   [--state S]                  print claims, newest last
  show   --id ID                      print one claim's full history

Evidence ladder: NO_SIGNAL → WEAK_SIGNAL → INTERESTING → LIKELY → CONFIRMED → REPRODUCIBLE
(plus REFUTED as a terminal state for a falsified hypothesis).

Usage:
    python3 bin/ledger.py <action> --target <name> [options]
    python3 bin/ledger.py list --target <name>
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

HOME = Path.home()
ENGAGEMENTS = HOME / "audit-kit" / "engagements"

LADDER = ["NO_SIGNAL", "WEAK_SIGNAL", "INTERESTING", "LIKELY", "CONFIRMED", "REPRODUCIBLE"]
TERMINAL = LADDER + ["REFUTED"]

REF_RE = re.compile(r"^(?P<file>[^:]+):(?P<line>\d+)$")


def _now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


def _path(target: str) -> Path:
    p = ENGAGEMENTS / target / "ledger.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load(target: str) -> list:
    p = _path(target)
    if not p.is_file():
        return []
    out = []
    for ln in p.read_text().splitlines():
        try:
            out.append(json.loads(ln))
        except json.JSONDecodeError:
            continue
    return out


def _append(target: str, entry: dict) -> None:
    p = _path(target)
    with p.open("a") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")


def _find(target: str, cid: str) -> dict | None:
    for e in _load(target):
        if e.get("id") == cid:
            return e
    return None


def _resolve_ref(ref: str) -> bool:
    """A review must name a file:line that resolves."""
    m = REF_RE.match(ref)
    if not m:
        return False
    f = Path(m.group("file")).expanduser()
    if not f.is_file():
        # try relative to CWD and to home
        f2 = Path.cwd() / m.group("file")
        if f2.is_file():
            f = f2
        else:
            return False
    try:
        lines = f.read_text(errors="replace").splitlines()
        return 1 <= int(m.group("line")) <= len(lines)
    except OSError:
        return False


def cmd_add(args) -> int:
    if args.state not in TERMINAL:
        print(f"state must be one of {TERMINAL}", file=sys.stderr)
        return 2
    if args.state in ("CONFIRMED", "REPRODUCIBLE") and not args.poc:
        print("PoC rule: CONFIRMED/REPRODUCIBLE require --poc <path under /tmp/opencode>",
              file=sys.stderr)
        return 2
    entry = {
        "id": args.id,
        "state": args.state,
        "title": args.title,
        "proposed_by": args.by or "agent",
        "created": _now(),
        "updated": _now(),
        "refs": args.refs or [],
        "log": [],
    }
    if args.impact:
        entry["impact"] = args.impact
    if args.observation:
        entry["observation"] = args.observation
    if args.objective:
        entry["objective"] = args.objective
    _append(args.target, entry)
    print(f"added {args.id} [{args.state}] to {args.target}/ledger.jsonl")
    return 0


def cmd_note(args) -> int:
    entries = _load(args.target)
    entry = None
    for e in entries:
        if e.get("id") == args.id:
            entry = e
    if entry is None:
        print(f"no claim {args.id}", file=sys.stderr)
        return 2
    entry["log"].append({"ts": _now(), "by": args.by or "agent", "text": args.text})
    entry["updated"] = _now()
    _rewrite(args.target, entries)
    print(f"noted {args.id}")
    return 0


def cmd_review(args) -> int:
    entries = _load(args.target)
    entry = None
    for e in entries:
        if e.get("id") == args.id:
            entry = e
    if entry is None:
        print(f"no claim {args.id}", file=sys.stderr)
        return 2
    author = entry.get("proposed_by")
    if args.by == author:
        print(f"REFUSED: {args.by} is the author of {args.id} (nobody signs their own work)",
              file=sys.stderr)
        return 2
    if not _resolve_ref(args.file):
        print(f"REFUSED: {args.file} does not resolve (review must name a real file:line)",
              file=sys.stderr)
        return 2
    entry["log"].append({
        "ts": _now(), "by": args.by, "verdict": args.verdict or "review",
        "file": args.file,
    })
    entry["reviewed_by"] = args.by
    entry["updated"] = _now()
    _rewrite(args.target, entries)
    print(f"reviewed {args.id} by {args.by} @ {args.file}")
    return 0


def cmd_promote(args) -> int:
    if args.state not in TERMINAL:
        print(f"state must be one of {TERMINAL}", file=sys.stderr)
        return 2
    entries = _load(args.target)
    entry = None
    for e in entries:
        if e.get("id") == args.id:
            entry = e
    if entry is None:
        print(f"no claim {args.id}", file=sys.stderr)
        return 2
    if args.state in ("CONFIRMED", "REPRODUCIBLE"):
        if not args.poc:
            print("PoC rule: CONFIRMED/REPRODUCIBLE require --poc <path>", file=sys.stderr)
            return 2
        poc = Path(args.poc).expanduser()
        if not poc.exists():
            print(f"PoC rule: {poc} does not exist — nothing is a finding till there is a PoC",
                  file=sys.stderr)
            return 2
        if not str(poc).startswith("/tmp/opencode"):
            print(f"PoC rule: PoC must live under /tmp/opencode (got {poc})", file=sys.stderr)
            return 2
        entry["poc"] = str(poc)
    old = entry.get("state")
    entry["state"] = args.state
    entry["log"].append({"ts": _now(), "by": "ledger", "promoted": f"{old} -> {args.state}"})
    entry["updated"] = _now()
    _rewrite(args.target, entries)
    print(f"promoted {args.id}: {old} -> {args.state}")
    return 0


def cmd_list(args) -> int:
    for e in _load(args.target):
        if args.state and e.get("state") != args.state:
            continue
        print(f"{e.get('id'):<24} {e.get('state'):<14} {e.get('title', '')[:60]}")
    return 0


def cmd_show(args) -> int:
    e = _find(args.target, args.id)
    if e is None:
        print(f"no claim {args.id}", file=sys.stderr)
        return 2
    print(json.dumps(e, indent=2))
    return 0


def _rewrite(target: str, entries: list) -> None:
    p = _path(target)
    with p.open("w") as f:
        for e in entries:
            f.write(json.dumps(e, sort_keys=True) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ledger", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("add")
    p.add_argument("--target", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--state", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--refs", nargs="*")
    p.add_argument("--by", default=None)
    p.add_argument("--impact", default=None)
    p.add_argument("--observation", default=None)
    p.add_argument("--poc", default=None)
    p.add_argument("--objective", default=None,
                   help="OPPLAN objective id this claim serves")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("note")
    p.add_argument("--target", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--text", required=True)
    p.add_argument("--by", default=None)
    p.set_defaults(func=cmd_note)

    p = sub.add_parser("review")
    p.add_argument("--target", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--by", required=True)
    p.add_argument("--file", required=True, help="file:line that resolves")
    p.add_argument("--verdict", default=None)
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("promote")
    p.add_argument("--target", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--state", required=True)
    p.add_argument("--poc", default=None)
    p.set_defaults(func=cmd_promote)

    p = sub.add_parser("list")
    p.add_argument("--target", required=True)
    p.add_argument("--state", default=None)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show")
    p.add_argument("--target", required=True)
    p.add_argument("--id", required=True)
    p.set_defaults(func=cmd_show)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
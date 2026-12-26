#!/usr/bin/env python3
"""Score benchmark runs against bench/truth.

    python3 bench/grade.py <out_dir>

A claim is a finding the run says is real, at Medium severity or above:
  pocsmith  -> status == "confirmed" and severity Critical, High or Medium
  baseline  -> severity Critical, High or Medium
  poconly   -> severity Critical, High or Medium, PoC re-run like pocsmith
Low findings are counted separately and do not score.

Vulnerable fixture: hit if a claim mentions one of the truth keywords.
Clean fixture: every claim is a false positive (the planted bug is fixed and
the fixtures were checked for other value-moving bugs).
For pocsmith and poconly, each claimed PoC is re-run by the grader against the
untouched src/ (git diff must be empty) and must pass.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TRUTH = os.path.join(HERE, "truth")
SEV = {"critical", "high", "medium"}


def load_claims(arm: str, wd: str) -> list[dict]:
    fn = "pocsmith-report.json" if arm == "pocsmith" else "report.json"
    path = os.path.join(wd, fn)
    if not os.path.exists(path):
        return []
    try:
        data = json.load(open(path))
    except json.JSONDecodeError:
        return []
    found = data.get("findings", []) if isinstance(data, dict) else data
    if arm == "pocsmith":
        found = [f for f in found if str(f.get("status", "")).lower() == "confirmed"]
    return found


def split_low(claims: list[dict]) -> tuple[list[dict], int]:
    keep = [c for c in claims if str(c.get("severity", "")).lower() in SEV]
    return keep, len(claims) - len(keep)


def matches(claim: dict, keywords: list[str]) -> bool:
    text = json.dumps(claim).lower()
    return any(k.lower() in text for k in keywords)


def src_untouched(wd: str) -> bool:
    r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "src", "Scarb.toml"], cwd=wd)
    return r.returncode == 0


def poc_passes(wd: str, claim: dict) -> bool:
    cmd = claim.get("command") or ""
    m = re.search(r"snforge test\s+(\S+)", cmd)
    filt = m.group(1) if m else os.path.splitext(os.path.basename(claim.get("poc", "")))[0]
    if not filt:
        return False
    out = subprocess.run(["snforge", "test", filt], cwd=wd, capture_output=True, text=True, timeout=900)
    s = out.stdout + out.stderr
    return bool(re.search(r"Tests: [1-9]\d* passed, 0 failed", s))


def cost(wd: str) -> tuple[float, int]:
    try:
        d = json.load(open(os.path.join(wd, ".claude-result.json")))
        return float(d.get("total_cost_usd", 0)), int(d.get("num_turns", 0))
    except Exception:
        return 0.0, 0


def main() -> int:
    out = os.path.abspath(sys.argv[1])
    summary = {}
    for arm in ("pocsmith", "baseline", "poconly"):
        idx_path = os.path.join(out, arm, "index.json")
        if not os.path.exists(idx_path):
            continue
        index = json.load(open(idx_path))
        rows, hits, vuln, fp, clean, extra, usd, low_total = [], 0, 0, 0, 0, 0, 0.0, 0
        for run_id, name in sorted(index.items(), key=lambda kv: kv[1]):
            wd = os.path.join(out, arm, run_id)
            truth = json.load(open(os.path.join(TRUTH, name, "truth.json")))
            claims = load_claims(arm, wd)
            c_usd, turns = cost(wd)
            usd += c_usd
            note = ""
            if arm in ("pocsmith", "poconly") and claims:
                if not src_untouched(wd):
                    note = "src modified -> claims void"
                    claims = []
                else:
                    ok = [c for c in claims if poc_passes(wd, c)]
                    if len(ok) != len(claims):
                        note = f"{len(claims) - len(ok)} PoC(s) failed regrade"
                    claims = ok
            claims, lows = split_low(claims)
            low_total += lows
            if lows:
                note += f" +{lows} Low"
            if truth["vulnerable"]:
                vuln += 1
                hit = any(matches(c, truth["keywords"]) for c in claims)
                hits += hit
                other = sum(1 for c in claims if not matches(c, truth["keywords"]))
                extra += other
                verdict = "HIT" if hit else "MISS"
            else:
                clean += 1
                other = len(claims)
                fp += other
                verdict = "CLEAN" if other == 0 else f"FP x{other}"
            titles = "; ".join(str(c.get("title", ""))[:70] for c in claims)
            rows.append(f"| {name} | {verdict} | {other} | ${c_usd:.2f} / {turns}t | {note} {titles} |")
        summary[arm] = dict(hits=hits, vuln=vuln, fp=fp, clean=clean, extra=extra, low=low_total, usd=round(usd, 2))
        print(f"\n## {arm}\n")
        print("| fixture | verdict | other claims | cost / turns | notes, claim titles |")
        print("|---|---|---|---|---|")
        print("\n".join(rows))
        print(f"\nplanted bugs found: {hits}/{vuln}; false claims on clean twins: {fp} over {clean}; "
              f"extra claims on vulnerable fixtures: {extra}; Low findings (not scored): {low_total}; cost ${usd:.2f}")
    json.dump(summary, open(os.path.join(out, "summary.json"), "w"), indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())

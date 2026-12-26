#!/usr/bin/env bash
# harpe_refresh.sh - refresh the harpe-scout target list and re-evaluate the best targets to hunt.
#
# Logs in with the stored credentials (curl POST /login), pulls the dashboard +
# /export, parses targets.json, runs harpe_evaluate.py, and reports any NEW
# targets since the last snapshot. No API reverse-engineering — it uses the
# site's own login + export with the team credentials.
#
# Usage: bash pipeline/bin/harpe_refresh.sh [TOP]
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KIT="$(cd "$HERE/../.." && pwd)"
ENG="$KIT/engagements/harpe-scout"
TOP="${1:-25}"
BASE="https://harpe-scout.pxxl.pro"
JAR="$(mktemp)"
CRED_FILE="$HOME/.harpe-scout-credentials"

mkdir -p "$ENG"

if [ ! -f "$CRED_FILE" ]; then
  echo "harpe_refresh: no credentials at $CRED_FILE" >&2
  exit 2
fi

CREDS="$(python3 -c "import json,sys; d=json.load(open('$CRED_FILE')); print(d['user']+'|'+d['pass'])")"
USER="${CREDS%%|*}"
PASS="${CREDS#*|}"

echo "[1/5] logging in as $USER ..."
LOGIN_CODE="$(curl -s -c "$JAR" -o /dev/null -w '%{http_code}' -X POST "$BASE/login" \
  --data-urlencode "email=$USER" --data-urlencode "password=$PASS")"
if [ "$LOGIN_CODE" != "303" ] && [ "$LOGIN_CODE" != "200" ]; then
  echo "harpe_refresh: login failed (HTTP $LOGIN_CODE)" >&2
  exit 3
fi

echo "[2/5] fetching dashboard + export ..."
curl -s -b "$JAR" -o "$ENG/dashboard.html" "$BASE/"
curl -s -b "$JAR" -o "$ENG/targets-export.md" "$BASE/export"

echo "[3/5] parsing targets ..."
python3 - "$ENG" <<'PY'
import re, json, html, sys
from pathlib import Path
eng = Path(sys.argv[1])
raw = (eng / "dashboard.html").read_text(encoding="utf-8", errors="replace")
tbody = re.search(r"<tbody>(.*?)</tbody>", raw, re.S)
rows = []
if tbody:
    for tr in re.findall(r"<tr>(.*?)</tr>", tbody.group(1), re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if not tds:
            continue
        slug = submit = None
        for m in re.finditer(r'href="(/program/[^"]+)"', tr):
            slug = m.group(1).split("/program/")[-1]; break
        for m in re.finditer(r'href="(https?://[^"]+)"', tr):
            submit = m.group(1); break
        cells = [html.unescape(re.sub(r"<[^>]+>", "", td)).strip() for td in tds]
        rows.append({
            "name": cells[0] if len(cells) > 0 else "",
            "platform": cells[1] if len(cells) > 1 else "",
            "tvl": cells[2] if len(cells) > 2 else "",
            "chains": cells[3] if len(cells) > 3 else "",
            "stars": cells[4] if len(cells) > 4 else "",
            "pushed": cells[5] if len(cells) > 5 else "",
            "gh_ok": cells[6] if len(cells) > 6 else "",
            "report": cells[7] if len(cells) > 7 else "",
            "slug": slug, "submit_url": submit,
        })
rows = [r for r in rows if r["name"]]
out = eng / "targets.json"
# detect new slugs vs previous snapshot
prev = set()
if out.is_file():
    try:
        prev = {r.get("slug") for r in json.loads(out.read_text()) if r.get("slug")}
    except Exception:
        prev = set()
now = {r.get("slug") for r in rows if r.get("slug")}
new = sorted(now - prev)
json.dump(rows, open(out, "w"), indent=1)
print(f"  parsed {len(rows)} targets")
if prev:
    print(f"  NEW since last refresh: {len(new)}")
    for s in new[:20]:
        nm = next((r['name'] for r in rows if r.get('slug')==s), s)
        print(f"    + {nm} ({s})")
    if len(new) > 20:
        print(f"    ... and {len(new)-20} more")
else:
    print("  (first snapshot — no baseline)")
PY

echo "[4/5] evaluating best targets to hunt (top $TOP) ..."
python3 "$HERE/harpe_evaluate.py" "$ENG/targets.json" \
  --top "$TOP" \
  --report "$ENG/top-targets.md" \
  --json "$ENG/top-targets.json"

echo "[5/5] done."
echo "  targets:    $ENG/targets.json"
echo "  top report: $ENG/top-targets.md"
echo "  top json:   $ENG/top-targets.json"
rm -f "$JAR"
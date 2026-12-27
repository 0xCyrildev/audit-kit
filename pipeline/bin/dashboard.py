#!/usr/bin/env python3
"""dashboard - a local web page to watch a hunt in real time.

Serves a single-page dashboard over stdlib http.server (no dependencies):
  - HUNT PROGRESS   stages completed, hypothesis/lead/claim counts, evidence-
                    ladder distribution (NO_SIGNAL -> REPRODUCIBLE)
  - LIVE GRAPH      polls the engagement artifacts on an interval so the page
                    updates as the hunt writes new ledger entries / leads
  - PROVENANCE WEB  a force-directed SVG graph of how findings are found and
                    where they originate: blindspots, crossref leads, fingerprint
                    exploit paths, and proofread deepening all connect to the
                    targets and ledger claims they produced, and claims link to
                    the file:line they cite. Node color = evidence state.

Reads an engagement directory (ledger.jsonl, reiterate-runbook.json, leads.json,
blindspots/, hypotheses.json, proofread-hypotheses.json, fingerprint.json,
abstraction.json, targets.json, scope.json) and rebuilds the graph on each poll.

Usage:
    python3 bin/dashboard.py [--engagement <dir>] [--port 8777] [--host 127.0.0.1]
    # then open http://127.0.0.1:8777
"""
from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

HOME = Path.home()
ENGAGEMENTS = HOME / "audit-kit" / "engagements"
LADDER = ["NO_SIGNAL", "WEAK_SIGNAL", "INTERESTING", "LIKELY", "CONFIRMED", "REPRODUCIBLE"]


def _read_json(p: Path):
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def _live_origin_split(runbook: dict) -> dict:
    """Origin ratio computed from the dispatches themselves — never the stored
    number, which goes stale the moment crossref/proofread append."""
    split: dict = {}
    for d in runbook.get("dispatches", []):
        o = d.get("origin", "unknown")
        split[o] = split.get(o, 0) + 1
    return split or runbook.get("origin_split", {})


def _read_jsonl(p: Path) -> list:
    if not p.is_file():
        return []
    out = []
    for ln in p.read_text().splitlines():
        try:
            out.append(json.loads(ln))
        except json.JSONDecodeError:
            continue
    return out


def build_state(engagement: Path) -> dict:
    """Aggregate every engagement artifact into a graph + stats payload."""
    ledger = _read_jsonl(engagement / "ledger.jsonl")
    runbook = _read_json(engagement / "reiterate-runbook.json") or {}
    leads_doc = _read_json(engagement / "leads.json") or {}
    blindspots = (_read_json(engagement / "blindspots" / "blindspots.json") or {}).get("blindspots", [])
    hypotheses = _read_json(engagement / "hypotheses.json") or {}
    proofread = _read_json(engagement / "proofread-hypotheses.json") or []
    fingerprint = _read_json(engagement / "fingerprint.json") or {}
    abstraction = _read_json(engagement / "abstraction.json") or {}
    targets = (_read_json(engagement / "targets.json") or {}).get("selected", [])
    scope = _read_json(engagement / "scope.json") or {}
    opplan_doc = _read_json(engagement / "opplan.json") or {}
    objectives = opplan_doc.get("objectives", [])

    nodes = []   # {id, label, kind, state?, group}
    edges = []   # {source, target, kind}
    seen_nodes = set()

    def node(nid, label, kind, state=None, group=""):
        if nid not in seen_nodes:
            seen_nodes.add(nid)
            nodes.append({"id": nid, "label": label, "kind": kind,
                          "state": state, "group": group})
        return nid

    def edge(s, t, kind):
        edges.append({"source": s, "target": t, "kind": kind})

    # --- target / engagement root ---
    tgt_name = engagement.name
    root = node("root", tgt_name, "engagement")

    # --- scope ---
    scope_docs = scope.get("docs", {})
    if scope_docs:
        sid = node("scope", f"scope: {len(scope_docs)} docs", "scope")
        edge(root, sid, "has")
    if scope.get("note"):
        sid = node("scope-note", "scope: confirm on platform", "scope")
        edge(root, sid, "has")

    # --- fingerprint exploit paths ---
    for i, p in enumerate(fingerprint.get("exploit_paths", [])[:12]):
        nid = node(f"fp-{i}", p.get("path_type", "exploit-path"), "fingerprint", group="fingerprint")
        edge(root, nid, "fingerprint")
        if p.get("file"):
            fid = node("file:" + p["file"], Path(p["file"]).name, "file", group="file")
            edge(nid, fid, "points-to")

    # --- blindspots ---
    bs_interesting = [b for b in blindspots if b.get("state") == "INTERESTING"]
    for b in bs_interesting[:20]:
        nid = node(f"bs-{b['id']}", b["id"], "blindspot", group="blindspot")
        edge(root, nid, "blindspot")

    # --- crossref leads ---
    for i, l in enumerate(leads_doc.get("leads", [])[:20]):
        nid = node(f"xr-{i}", l.get("pattern", "lead"), "crossref", group="crossref")
        edge(root, nid, "crossref")
        if l.get("file"):
            fid = node("file:" + l["file"], Path(l["file"]).name, "file", group="file")
            edge(nid, fid, "points-to")

    # --- proofread deepened hypotheses ---
    for i, h in enumerate(proofread[:20]):
        nid = node(f"pr-{i}", h.get("deepening_type", "deepen"), "proofread", group="proofread")
        edge(root, nid, "proofread")
        src = h.get("source_id")
        if src:
            # link to the source claim/lead if we have a node for it
            for pref in ("bs-", "xr-", "pr-"):
                if src.startswith(pref.replace("-", "")) or src in src:
                    pass
            edge(nid, node("src:" + src, src[:24], "source"), "deepens")

    # --- ledger claims (the findings), colored by state ---
    for c in ledger:
        cid = c.get("id", "?")
        state = c.get("state", "NO_SIGNAL")
        nid = node(f"claim:{cid}", cid, "claim", state=state, group="claim")
        edge(root, nid, "claim")
        for ref in c.get("refs", [])[:3]:
            f = ref.split(":")[0]
            if f:
                fid = node("file:" + f, Path(f).name, "file", group="file")
                edge(nid, fid, "cites")

    # --- objectives (OPPLAN DAG): progress table + provenance edges ---
    obj_by_status = {}
    ready_objs, blocked_objs = [], []
    for o in objectives:
        st = o.get("status", "?")
        obj_by_status[st] = obj_by_status.get(st, 0) + 1
        nid = node(f"obj:{o['id']}", o["id"], "objective", group="objective")
        edge(root, nid, "objective")
        if st == "ready":
            ready_objs.append(o["id"])
        if st == "blocked":
            blocked_objs.append({"id": o["id"],
                                 "reason": o.get("blocked_reason", "?")})
        if o.get("status") == "completed" and o.get("outcome") == "finding":
            # link completed attack objectives to their evidence
            for ev in o.get("evidence", [])[:2]:
                eid = node("ev:" + ev, Path(ev).name, "evidence", group="evidence")
                edge(nid, eid, "evidence")
        for dep in o.get("depends_on", [])[:4]:
            edge(f"obj:{dep}", nid, "prerequisite")

    # --- stats ---
    state_counts = {s: 0 for s in LADDER}
    for c in ledger:
        st = c.get("state", "NO_SIGNAL")
        if st in state_counts:
            state_counts[st] += 1
    stats = {
        "engagement": tgt_name,
        "claims": len(ledger),
        "by_state": state_counts,
        "blindspots_interesting": len(bs_interesting),
        "crossref_leads": len(leads_doc.get("leads", [])),
        "proofread_hypotheses": len(proofread),
        "fingerprint_exploit_paths": len(fingerprint.get("exploit_paths", [])),
        "runbook_dispatches": len(runbook.get("dispatches", [])),
        "dispatch_origins": _live_origin_split(runbook),
        "opplan": {
            "total": len(objectives),
            "by_status": obj_by_status,
            "ready": ready_objs,
            "blocked": blocked_objs,
            "revision": opplan_doc.get("revision"),
        },
        "targets_selected": len(targets),
        "nodes": len(nodes),
        "edges": len(edges),
        "scope_note": scope.get("note"),
        "bounty_urls": scope.get("bounty_urls", []),
    }
    return {"stats": stats, "nodes": nodes, "edges": edges, "ladder": LADDER}


HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>audit-kit — hunt dashboard</title>
<style>
  :root { --void:#0B0B0B; --ink:#161616; --graphite:#2A2A28; --ash:#8C8A84;
          --bone:#F2EFE6; --spark:#fff; --no:#555; --weak:#7a6; --int:#ca0;
          --lik:#e80; --conf:#0a8; --rep:#0cf; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--void); color:var(--bone);
         font-family:Inter,system-ui,sans-serif; }
  header { padding:18px 24px; border-bottom:1px solid var(--graphite);
           display:flex; align-items:baseline; gap:16px; flex-wrap:wrap; }
  h1 { font-size:16px; letter-spacing:.14em; text-transform:uppercase; margin:0; }
  .sub { color:var(--ash); font-size:12px; letter-spacing:.06em; }
  select, button { background:var(--ink); color:var(--bone); border:1px solid var(--graphite);
                   padding:6px 10px; font-family:inherit; font-size:12px; }
  .wrap { display:grid; grid-template-columns:320px 1fr; gap:0; height:calc(100vh - 61px); }
  .side { border-right:1px solid var(--graphite); padding:18px; overflow:auto; }
  .card { background:var(--ink); border:1px solid var(--graphite); padding:14px; margin-bottom:14px; }
  .card h2 { font-size:11px; letter-spacing:.18em; text-transform:uppercase; color:var(--ash);
             margin:0 0 10px; }
  .stat { display:flex; justify-content:space-between; font-size:13px; padding:3px 0; }
  .stat .n { font-variant-numeric:tabular-nums; }
  .ladder { display:flex; flex-direction:column; gap:5px; }
  .rung { display:flex; align-items:center; gap:8px; font-size:12px; }
  .dot { width:10px; height:10px; border-radius:50%; }
  .bar { flex:1; height:8px; background:var(--graphite); border-radius:4px; overflow:hidden; }
  .bar > span { display:block; height:100%; }
  #graph { width:100%; height:100%; }
  .note { color:var(--ash); font-size:11px; line-height:1.5; }
  .legend { display:flex; flex-wrap:wrap; gap:10px; font-size:11px; color:var(--ash); margin-top:8px; }
  .legend span { display:flex; align-items:center; gap:5px; }
  a { color:var(--bone); }
</style></head>
<body>
<header>
  <h1>audit-kit · hunt dashboard</h1>
  <span class="sub" id="eng">—</span>
  <select id="sel"></select>
  <span class="sub" id="poll">polling…</span>
</header>
<div class="wrap">
  <div class="side">
    <div class="card"><h2>Hunt progress</h2><div id="stats"></div></div>
    <div class="card"><h2>Objectives · OPPLAN</h2><div id="opplan" class="note">—</div></div>
    <div class="card"><h2>Evidence ladder</h2><div class="ladder" id="ladder"></div></div>
    <div class="card"><h2>Scope</h2><div class="note" id="scope">—</div></div>
    <div class="card"><h2>Provenance web</h2>
      <div class="note">How findings are found and where they originate.
      Node color = evidence state; lines = origin/citation links.</div>
      <div class="legend">
        <span><span class="dot" style="background:var(--no)"></span>NO_SIGNAL</span>
        <span><span class="dot" style="background:var(--weak)"></span>WEAK</span>
        <span><span class="dot" style="background:var(--int)"></span>INTERESTING</span>
        <span><span class="dot" style="background:var(--lik)"></span>LIKELY</span>
        <span><span class="dot" style="background:var(--conf)"></span>CONFIRMED</span>
        <span><span class="dot" style="background:var(--rep)"></span>REPRODUCIBLE</span>
      </div>
    </div>
  </div>
  <svg id="graph"></svg>
</div>
<script>
const STATE_COLOR = {NO_SIGNAL:"#555",WEAK_SIGNAL:"#7a6",INTERESTING:"#ca0",
  LIKELY:"#e80",CONFIRMED:"#0a8",REPRODUCIBLE:"#0cf"};
const KIND_COLOR = {engagement:"#fff",claim:"#ca0",blindspot:"#88f",crossref:"#f88",
  fingerprint:"#8f8",proofread:"#fa8",file:"#666",scope:"#aaa",source:"#888",
  objective:"#8ff",evidence:"#f8f"};
let current = null, timer = null;

function fmt(n){ return (n==null?"—":n); }

function renderStats(s){
  const rows = [
    ["Claims", s.claims], ["Blindspots (interesting)", s.blindspots_interesting],
    ["Crossref leads", s.crossref_leads], ["Proofread hypotheses", s.proofread_hypotheses],
    ["Fingerprint exploit paths", s.fingerprint_exploit_paths],
    ["Runbook dispatches", s.runbook_dispatches],
    ["… of which valueflow narratives", (s.dispatch_origins && s.dispatch_origins.valueflow) || 0], ["Targets selected", s.targets_selected],
    ["Graph nodes / edges", s.nodes+" / "+s.edges],
  ];
  document.getElementById("stats").innerHTML =
    rows.map(([k,v])=>`<div class="stat"><span>${k}</span><span class="n">${fmt(v)}</span></div>`).join("");
  const max = Math.max(1, ...Object.values(s.by_state));
  document.getElementById("ladder").innerHTML = s.ladder.map(st=>{
    const n = s.by_state[st]||0;
    return `<div class="rung"><span class="dot" style="background:${STATE_COLOR[st]}"></span>
      <span style="width:96px">${st}</span>
      <span class="bar"><span style="width:${(n/max*100)}%;background:${STATE_COLOR[st]}"></span></span>
      <span class="n" style="width:26px;text-align:right">${n}</span></div>`;
  }).join("");
  const sc = document.getElementById("scope");
  sc.textContent = s.scope_note || "scope docs present";
  if (s.bounty_urls && s.bounty_urls.length)
    sc.innerHTML += "<br>"+s.bounty_urls.slice(0,3).map(u=>`<a href="${u}">${u}</a>`).join("<br>");
  const op = s.opplan || {total:0, by_status:{}, ready:[], blocked:[]};
  if (op.total) {
    let h = `<div class="stat"><span>objectives</span><span class="n">${op.total}</span></div>`;
    for (const [st,n] of Object.entries(op.by_status))
      h += `<div class="stat"><span>${st}</span><span class="n">${n}</span></div>`;
    if (op.ready.length)
      h += `<div class="note" style="margin-top:6px">ready: ${op.ready.join(", ")}</div>`;
    if (op.blocked.length)
      h += `<div class="note" style="margin-top:6px;color:#ca0">blocked ≠ coverage:<br>` +
           op.blocked.map(b=>`${b.id}: ${b.reason.slice(0,80)}`).join("<br>") + `</div>`;
    document.getElementById("opplan").innerHTML = h;
  } else {
    document.getElementById("opplan").textContent = "no opplan.json yet";
  }
}

// simple force-directed layout
function layout(nodes, edges, W, H){
  const idx = {}; nodes.forEach((n,i)=>{ idx[n.id]=i;
    n.x = W/2 + (Math.cos(i/nodes.length*2*Math.PI))*Math.min(W,H)*0.32;
    n.y = H/2 + (Math.sin(i/nodes.length*2*Math.PI))*Math.min(W,H)*0.32;
    n.vx=0; n.vy=0; });
  const root = nodes.findIndex(n=>n.kind==="engagement");
  for (let it=0; it<220; it++){
    // repulsion
    for (let i=0;i<nodes.length;i++) for (let j=i+1;j<nodes.length;j++){
      let dx=nodes[i].x-nodes[j].x, dy=nodes[i].y-nodes[j].y;
      let d2=dx*dx+dy*dy+0.01; let f=2600/d2;
      let d=Math.sqrt(d2); dx/=d; dy/=d;
      nodes[i].vx+=dx*f; nodes[i].vy+=dy*f; nodes[j].vx-=dx*f; nodes[j].vy-=dy*f;
    }
    // springs
    for (const e of edges){ const a=idx[e.source], b=idx[e.target];
      if(a==null||b==null) continue;
      let dx=nodes[b].x-nodes[a].x, dy=nodes[b].y-nodes[a].y;
      let d=Math.sqrt(dx*dx+dy*dy)+0.01; let f=(d-90)*0.008;
      dx/=d; dy/=d; nodes[a].vx+=dx*f*d*0.02; nodes[a].vy+=dy*f*d*0.02;
      nodes[b].vx-=dx*f*d*0.02; nodes[b].vy-=dy*f*d*0.02; }
    // center gravity + root pin
    for (let i=0;i<nodes.length;i++){
      nodes[i].vx += (W/2-nodes[i].x)*0.0009; nodes[i].vy += (H/2-nodes[i].y)*0.0009;
      if(i===root){ nodes[i].x=W/2; nodes[i].y=H/2; nodes[i].vx=0; nodes[i].vy=0; continue; }
      nodes[i].x += Math.max(-12,Math.min(12,nodes[i].vx));
      nodes[i].y += Math.max(-12,Math.min(12,nodes[i].vy));
      nodes[i].vx*=0.86; nodes[i].vy*=0.86;
    }
  }
}

function drawGraph(state){
  const svg = document.getElementById("graph");
  const W = svg.clientWidth||900, H = svg.clientHeight||700;
  svg.setAttribute("viewBox",`0 0 ${W} ${H}`);
  const nodes = state.nodes, edges = state.edges;
  layout(nodes, edges, W, H);
  const idx={}; nodes.forEach((n,i)=>idx[n.id]=i);
  let s = "";
  for (const e of edges){ const a=idx[e.source],b=idx[e.target]; if(a==null||b==null)continue;
    s+=`<line x1="${nodes[a].x}" y1="${nodes[a].y}" x2="${nodes[b].x}" y2="${nodes[b].y}"
        stroke="#2A2A28" stroke-width="1"/>`; }
  for (const n of nodes){
    const r = n.kind==="engagement"?11 : n.kind==="claim"?7 : n.kind==="file"?3.5 : 5.5;
    const fill = n.kind==="claim" ? (STATE_COLOR[n.state]||"#ca0") : (KIND_COLOR[n.kind]||"#888");
    s+=`<circle cx="${n.x}" cy="${n.y}" r="${r}" fill="${fill}" opacity="0.92">
        <title>${n.label}${n.state?" ["+n.state+"]":""} (${n.kind})</title></circle>`;
    if(n.kind!=="file") s+=`<text x="${n.x}" y="${n.y-r-3}" fill="#8C8A84" font-size="9"
        text-anchor="middle">${n.label.length>18?n.label.slice(0,17)+"…":n.label}</text>`;
  }
  svg.innerHTML = s;
}

async function load(){
  const sel = document.getElementById("sel");
  const eng = sel.value;
  const r = await fetch("/api/engagement/"+encodeURIComponent(eng));
  const state = await r.json();
  current = state;
  document.getElementById("eng").textContent = state.stats.engagement;
  renderStats(state.stats);
  drawGraph(state);
  document.getElementById("poll").textContent = "updated "+new Date().toLocaleTimeString();
}

async function init(){
  const r = await fetch("/api/engagements");
  const list = await r.json();
  const sel = document.getElementById("sel");
  sel.innerHTML = list.map(e=>`<option value="${e}">${e}</option>`).join("");
  sel.onchange = ()=>{ load(); };
  await load();
  timer = setInterval(load, 4000); // real-time poll
}
window.addEventListener("resize", ()=>{ if(current) drawGraph(current); });
init();
</script>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    engagement_override = None

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/" or u.path == "/index.html":
            self._send(200, HTML, "text/html; charset=utf-8")
        elif u.path == "/api/engagements":
            engs = sorted(p.name for p in ENGAGEMENTS.glob("*") if p.is_dir()
                          and (p / "ledger.jsonl").is_file() or (p / "targets.json").is_file())
            self._send(200, engs)
        elif u.path.startswith("/api/engagement/"):
            name = u.path.split("/api/engagement/", 1)[1]
            eng = ENGAGEMENTS / name
            if not eng.is_dir():
                self._send(404, {"error": "no such engagement"})
                return
            self._send(200, build_state(eng))
        else:
            self._send(404, {"error": "not found"})


def main(argv=None):
    ap = argparse.ArgumentParser(prog="dashboard", description=__doc__)
    ap.add_argument("--engagement", default=None)
    ap.add_argument("--port", type=int, default=8777)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args(argv)
    Handler.engagement_override = args.engagement
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{args.port}"
    print(f"[dashboard] serving on {url}")
    print(f"[dashboard] engagements dir: {ENGAGEMENTS}")
    if args.engagement:
        print(f"[dashboard] default engagement: {args.engagement}")
    print("[dashboard] Ctrl-C to stop")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[dashboard] stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
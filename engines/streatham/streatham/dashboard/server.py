"""Localhost-only engagement dashboard.

Standard library only. Serves the single-page graph viewer and two read-only JSON APIs:

    GET /          -> static/index.html
    GET /api/graph -> the engagement graph, projected from the store on every request
    GET /api/feed  -> recent pass-log lines

The server binds 127.0.0.1 and nothing else. It is a viewer: it exposes no command, no write
endpoint and no path parameter, so there is nothing to traverse and nothing to mutate.

The viewer page is vendored from the Rogue Kali corpus (see knowledge/ATTRIBUTION.md); it loads
cytoscape.js from a CDN and degrades to a message when that is unavailable, while the JSON APIs
keep working offline.
"""

from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..graph import build_graph

HERE = Path(__file__).resolve().parent
INDEX_HTML = HERE / "static" / "index.html"
LOOPBACK = "127.0.0.1"


def viewer_graph(graph: dict) -> dict:
    """Adapt Streatham's graph projection to the viewer's node/edge schema."""
    nodes = []
    for node in graph["nodes"]:
        if node["kind"] == "claim":
            ntype = ("finding" if node["status"] in {"poc-confirmed", "partially-confirmed"}
                     else "static" if node["status"] == "statically-confirmed" else "claim")
            props = {
                "status": node["status"], "severity": node["severity"],
                "claim_type": node["claim_type"], "attack_class": node["attack_class"],
                "produced_by": node["produced_by"], "component": node["component"],
                "asset": node["asset"], "hypothesis": node["hypothesis"],
                "checklist_items": node["checklist_items"], "vectors": node["vectors"],
            }
        else:
            ntype = "interaction"
            props = {k: node.get(k) for k in ("status", "claim", "from_agent", "to_agent",
                                             "question", "responder", "verdict", "basis")}
        nodes.append({
            "id": node["id"], "type": ntype, "label": node["id"],
            "scope": "in", "props": props, "source_tool": "streatham",
        })
    edges = [
        {"source": edge["from"], "target": edge["to"], "rel": edge["relation"]}
        for edge in graph["edges"]
    ]
    return {"target": graph["engagement_id"], "nodes": nodes, "edges": edges}


def feed_lines(path: Path, limit: int = 200) -> list:
    if not path.is_file():
        return []
    lines = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            row = json.loads(raw)
        except ValueError:
            lines.append(raw)
            continue
        if isinstance(row, dict):
            bits = [str(row.get("at", ""))[:19], str(row.get("event", ""))]
            for key in ("role", "claim_id", "challenger", "pass", "verdict", "status"):
                if row.get(key) is not None:
                    bits.append(f"{key}={row[key]}")
            lines.append(" ".join(b for b in bits if b))
        else:
            lines.append(raw)
    return lines[-limit:]


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "StreathamDashboard/1.0"

    # ---- response helpers ------------------------------------------------
    def _send_bytes(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, obj, status=200):
        self._send_bytes(status, json.dumps(obj).encode("utf-8"),
                         "application/json; charset=utf-8")

    def _send_json_error(self, message, status=404, **extra):
        payload = {"error": message}
        payload.update(extra)
        self._send_json(payload, status=status)

    # ---- routes ----------------------------------------------------------
    def do_GET(self):
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        if path in ("/", "/index.html"):
            return self._serve_index()
        if path == "/api/graph":
            return self._serve_graph()
        if path == "/api/feed":
            return self._serve_feed()
        self._send_json_error("not found: %s" % path, status=404)

    def do_HEAD(self):
        self.do_GET()

    # Every other method is refused: this is a read-only viewer.
    def _refuse(self):
        self._send_json_error("read-only dashboard: %s is not supported" % self.command,
                              status=405)

    do_POST = do_PUT = do_PATCH = do_DELETE = _refuse

    def _serve_index(self):
        try:
            body = INDEX_HTML.read_bytes()
        except OSError as exc:
            self._send_bytes(500, ("<h1>dashboard index.html missing</h1><pre>%s</pre>"
                                   % exc).encode("utf-8"), "text/html; charset=utf-8")
            return
        self._send_bytes(200, body, "text/html; charset=utf-8")

    def _serve_graph(self):
        try:
            graph = viewer_graph(build_graph(self.server.store))
        except Exception as exc:  # noqa: BLE001 - a viewer must not crash the server
            return self._send_json_error("could not project the graph: %s" % exc,
                                          status=500, nodes=[], edges=[])
        self._send_json(graph)

    def _serve_feed(self):
        path = self.server.feed_path
        self._send_json({"lines": feed_lines(path) if path else []})

    def log_message(self, fmt, *args):  # quieter, single-line logging off by default
        if getattr(self.server, "verbose", False):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, store, port: int = 8787, feed_path: Path | None = None,
                 verbose: bool = False):
        # SECURITY: loopback only, by construction. There is no host parameter.
        super().__init__((LOOPBACK, port), DashboardHandler)
        self.store = store
        self.feed_path = feed_path
        self.verbose = verbose

    @property
    def url(self) -> str:
        host, port = self.server_address[:2]
        return f"http://{host}:{port}"


def serve(store, port: int = 8787, feed_path: Path | None = None,
          verbose: bool = False) -> DashboardServer:
    return DashboardServer(store, port=port, feed_path=feed_path, verbose=verbose)


def main(argv=None, store=None) -> int:
    parser = argparse.ArgumentParser(
        prog="streatham dashboard",
        description="Localhost engagement-graph viewer (127.0.0.1 only).")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--feed", default=None, help="JSONL file to show in the live feed")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    if store is None:
        parser.error("dashboard needs an engagement store")
    httpd = serve(store, port=args.port,
                  feed_path=Path(args.feed).expanduser() if args.feed else None,
                  verbose=args.verbose)
    print(f"dashboard on {httpd.url} (127.0.0.1 only; Ctrl-C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0

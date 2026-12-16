"""Parser for masscan JSON output (-oJ).

masscan -oJ writes a JSON array of records like::

    [{"ip": "10.0.0.5", "ports": [{"port": 443, "proto": "tcp",
      "status": "open"}]}]

Emits one host node per ip and one service node per open port, with a
"runs-on" edge from each service to its host, conforming to CONTRACT.md
Section 1.
"""
import json

SOURCE_TOOL = "masscan"


def parse(path):
    """Parse a masscan -oJ file into {"nodes": [...], "edges": [...]}."""
    nodes = []
    edges = []
    seen = set()

    def add_node(node):
        if node["id"] in seen:
            return
        seen.add(node["id"])
        nodes.append(node)

    try:
        fh = open(path, "r")
    except (FileNotFoundError, OSError):
        return {"nodes": nodes, "edges": edges}

    with fh:
        try:
            data = json.load(fh)
        except ValueError:
            return {"nodes": nodes, "edges": edges}

    if not isinstance(data, list):
        return {"nodes": nodes, "edges": edges}

    for rec in data:
        if not isinstance(rec, dict):
            continue
        ip = rec.get("ip")
        if not ip:
            continue

        host_id = "host:%s" % ip
        add_node({
            "id": host_id,
            "type": "host",
            "label": str(ip),
            "scope": "unknown",
            "props": {"ip": ip},
            "source_tool": SOURCE_TOOL,
        })

        ports = rec.get("ports") or []
        if not isinstance(ports, list):
            continue
        for p in ports:
            if not isinstance(p, dict):
                continue
            if p.get("status") not in (None, "open"):
                continue
            portid = p.get("port")
            if portid is None:
                continue
            proto = p.get("proto")

            try:
                port_num = int(portid)
            except (ValueError, TypeError):
                port_num = portid

            service_id = "service:%s:%s" % (ip, portid)
            label = "%s/%s" % (portid, proto) if proto else str(portid)
            add_node({
                "id": service_id,
                "type": "service",
                "label": label,
                "scope": "unknown",
                "props": {
                    "port": port_num,
                    "proto": proto,
                    "status": p.get("status", "open"),
                },
                "source_tool": SOURCE_TOOL,
            })
            edges.append({
                "source": service_id,
                "target": host_id,
                "rel": "runs-on",
            })

    return {"nodes": nodes, "edges": edges}

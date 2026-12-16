"""Parser for nmap XML output (-oX).

Emits one host node per host and one service node per open port, with a
"runs-on" edge from each service to its host, conforming to CONTRACT.md Section 1.
"""
import xml.etree.ElementTree as ET

SOURCE_TOOL = "nmap"


def _text(el, default=""):
    return el if el is not None else default


def parse(path):
    """Parse an nmap XML file into {"nodes": [...], "edges": [...]}."""
    nodes = []
    edges = []
    seen_nodes = set()

    def add_node(node):
        if node["id"] in seen_nodes:
            return
        seen_nodes.add(node["id"])
        nodes.append(node)

    try:
        tree = ET.parse(path)
    except (ET.ParseError, FileNotFoundError, OSError):
        return {"nodes": nodes, "edges": edges}
    root = tree.getroot()

    for host in root.findall("host"):
        # Resolve the IP address (prefer ipv4, fall back to any addr).
        ip = None
        for addr in host.findall("address"):
            atype = addr.get("addrtype", "")
            if atype in ("ipv4", "ipv6"):
                ip = addr.get("addr")
                break
        if ip is None:
            addr = host.find("address")
            ip = addr.get("addr") if addr is not None else None
        if not ip:
            continue

        # Optional hostname for a nicer label.
        hostname = None
        hn = host.find("hostnames/hostname")
        if hn is not None:
            hostname = hn.get("name")

        host_id = "host:%s" % ip
        host_label = hostname or ip
        add_node({
            "id": host_id,
            "type": "host",
            "label": host_label,
            "scope": "unknown",
            "props": {"ip": ip, "hostname": hostname} if hostname else {"ip": ip},
            "source_tool": SOURCE_TOOL,
        })

        for port in host.findall("ports/port"):
            state = port.find("state")
            if state is not None and state.get("state") != "open":
                continue
            portid = port.get("portid")
            if not portid:
                continue
            svc = port.find("service")
            service_name = product = version = None
            if svc is not None:
                service_name = svc.get("name")
                product = svc.get("product")
                version = svc.get("version")

            label_parts = []
            label_parts.append(service_name or "unknown")
            if product:
                pv = product
                if version:
                    pv += " " + version
                label_parts.append(pv)
            label = " / ".join(label_parts)

            try:
                port_num = int(portid)
            except ValueError:
                port_num = portid

            service_id = "service:%s:%s" % (ip, portid)
            add_node({
                "id": service_id,
                "type": "service",
                "label": label,
                "scope": "unknown",
                "props": {
                    "port": port_num,
                    "service": service_name,
                    "product": product,
                    "version": version,
                },
                "source_tool": SOURCE_TOOL,
            })
            edges.append({
                "source": service_id,
                "target": host_id,
                "rel": "runs-on",
            })

    return {"nodes": nodes, "edges": edges}

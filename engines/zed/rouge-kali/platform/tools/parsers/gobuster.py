"""Parser for gobuster dir default text output.

gobuster dir writes human-readable lines such as::

    /admin                (Status: 200) [Size: 1234]
    /backup               (Status: 301) [Size: 0] [--> /backup/]

and usually a banner block of ``===...`` / ``[+] Url: http://host`` lines at the
top. We extract the base URL from a ``Url:`` banner line when present so paths
can be joined into full endpoints; otherwise we store the bare path. Parsing is
regex-based and robust to banner / blank lines, conforming to CONTRACT.md
Section 1.
"""
import re

SOURCE_TOOL = "gobuster"

# A result line: a path, then "(Status: NNN)", optionally "[Size: NNN]".
_RESULT_RE = re.compile(
    r"^(?P<path>/\S*)\s+\(Status:\s*(?P<status>\d+)\)"
    r"(?:\s*\[Size:\s*(?P<size>\d+)\])?"
)
# A banner line carrying the base URL, e.g. "[+] Url: http://web.example.com".
_URL_RE = re.compile(r"Url:\s*(?P<url>https?://\S+)", re.IGNORECASE)


def parse(path):
    """Parse a gobuster dir text file into {"nodes": [...], "edges": [...]}."""
    nodes = []
    edges = []
    seen = set()

    try:
        fh = open(path, "r")
    except (FileNotFoundError, OSError):
        return {"nodes": nodes, "edges": edges}

    base = None
    with fh:
        for line in fh:
            line = line.rstrip("\n")
            stripped = line.strip()
            if not stripped:
                continue

            # Pick up the base URL from a banner line (before results appear).
            m_url = _URL_RE.search(stripped)
            if m_url and base is None:
                base = m_url.group("url").rstrip("/")
                continue

            m = _RESULT_RE.match(stripped)
            if not m:
                continue

            rel_path = m.group("path")
            if base:
                full = base + rel_path
            else:
                full = rel_path

            endpoint_id = "endpoint:%s" % full
            if endpoint_id in seen:
                continue
            seen.add(endpoint_id)

            status = int(m.group("status"))
            size = m.group("size")
            props = {
                "status": status,
                "size": int(size) if size is not None else None,
                "path": rel_path,
            }

            nodes.append({
                "id": endpoint_id,
                "type": "endpoint",
                "label": "%s [%s]" % (full, status),
                "scope": "unknown",
                "props": props,
                "source_tool": SOURCE_TOOL,
            })

    return {"nodes": nodes, "edges": edges}

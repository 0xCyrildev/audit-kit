"""Map live CVE intelligence onto the engagement graph.

service node (props.product / props.version)
    -> NVD search -> conservative product match -> EPSS + CISA KEV enrichment
    -> ``cve`` nodes + ``cve --affects--> service`` edges.

Matching is deliberately conservative: a CVE is attached only when the
service's product name really appears in the CVE's vulnerable-CPE list or (as
a whole word) in its description. Each node records ``props.product_match`` so
a human can audit why it was attached. These are CANDIDATES from version
banners, not confirmed findings.

Standard library only.
"""

import re

from ..util import make_id

from . import sources

SOURCE_TOOL = "cveintel"
DESCRIPTION_MAX = 300
URGENT_EPSS = 0.5
NVD_RESULTS_PER_SERVICE = 20


# ---------------------------------------------------------------------------
# Matching helpers
# ---------------------------------------------------------------------------
def _norm(text):
    """Lowercase and collapse non-alphanumerics to '_' (CPE-style token)."""
    return re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")


def _version_tuple(version):
    """'8.9p1' -> (8, 9, 1); None when there are no numeric components."""
    nums = re.findall(r"\d+", str(version or ""))
    return tuple(int(n) for n in nums) if nums else None


def _cmp(a, b):
    width = max(len(a), len(b))
    a = a + (0,) * (width - len(a))
    b = b + (0,) * (width - len(b))
    return (a > b) - (a < b)


def _version_verdict(version, match):
    """Check a service version against one cpeMatch entry.

    Returns "in-range", "out-of-range" or "unverified" (cannot tell).
    """
    have = _version_tuple(version)
    if have is None:
        return "unverified"
    bounds = [(k, _version_tuple(match.get(k))) for k in (
        "versionStartIncluding", "versionStartExcluding",
        "versionEndIncluding", "versionEndExcluding") if match.get(k)]
    if bounds:
        if any(v is None for _, v in bounds):
            return "unverified"
        for key, bound in bounds:
            c = _cmp(have, bound)
            if ((key == "versionStartIncluding" and c < 0) or
                    (key == "versionStartExcluding" and c <= 0) or
                    (key == "versionEndIncluding" and c > 0) or
                    (key == "versionEndExcluding" and c >= 0)):
                return "out-of-range"
        return "in-range"
    # No range: the criteria itself may pin an exact version.
    parts = match.get("criteria", "").split(":")
    cpe_version = parts[5] if len(parts) > 5 else "*"
    if cpe_version in ("*", "-", ""):
        return "unverified"
    pinned = _version_tuple(cpe_version)
    if pinned is None:
        return "unverified"
    return "in-range" if _cmp(have, pinned) == 0 else "out-of-range"


def product_match(product, version, record):
    """Decide whether an NVD record really concerns ``product``.

    Returns an audit string (truthy) when it matches, else None.
    """
    token = _norm(product)
    if not token:
        return None

    cpe_hits = []
    for match in record.get("cpe_matches") or []:
        parts = match.get("criteria", "").split(":")
        if len(parts) > 4 and _norm(parts[4]) == token:
            cpe_hits.append(match)
    if cpe_hits:
        verdicts = [_version_verdict(version, m) for m in cpe_hits] if version \
            else ["unverified"] * len(cpe_hits)
        for wanted in ("in-range", "unverified"):
            if wanted in verdicts:
                hit = cpe_hits[verdicts.index(wanted)]
                return "cpe-product '%s' in %s (version %s: %s)" % (
                    product, hit["criteria"], version or "n/a", wanted)
        # CPE data lists this product but every entry excludes our version.
        return None

    words = [re.escape(w) for w in re.split(r"[^A-Za-z0-9]+", str(product)) if w]
    if not words:
        return None
    pattern = r"(?<![A-Za-z0-9])" + r"[\s_\-]*".join(words) + r"(?![A-Za-z0-9])"
    if re.search(pattern, record.get("description") or "", re.IGNORECASE):
        return "description mentions '%s' (version %s: unverified)" % (
            product, version or "n/a")
    return None


def cpe_for_service(service_node):
    """Build a CPE 2.3 name from the node's own props, or None.

    Only uses a CPE the scanner supplied (``props.cpe``, e.g. nmap's
    ``cpe:/a:vendor:product:version``); vendors are never guessed.
    """
    raw = ((service_node.get("props") or {}).get("cpe") or "")
    if isinstance(raw, (list, tuple)):
        raw = raw[0] if raw else ""
    raw = str(raw).strip()
    if raw.startswith("cpe:2.3:"):
        parts = raw.split(":")
    elif raw.startswith("cpe:/"):
        parts = ["cpe", "2.3"] + raw[len("cpe:/"):].split(":")
    else:
        return None
    parts = [p if p else "*" for p in parts]
    if len(parts) < 6 or "*" in parts[2:6]:
        return None  # cpeName needs part, vendor, product and version
    parts = (parts + ["*"] * 13)[:13]
    return ":".join(parts)


def _priority(props):
    epss = props.get("epss")
    if props.get("kev") or (epss is not None and epss >= URGENT_EPSS):
        return "urgent"
    return "normal"


def _trim(text, limit=DESCRIPTION_MAX):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def cve_nodes_for_service(service_node, api_key=None):
    """Return {"nodes": [...], "edges": [...]} of CVEs affecting one service.

    Out-of-scope services and services without a product yield nothing.
    """
    result = {"nodes": [], "edges": []}
    if not isinstance(service_node, dict) or service_node.get("scope") == "out":
        return result
    props = service_node.get("props") or {}
    product = str(props.get("product") or "").strip()
    version = str(props.get("version") or "").strip()
    service_id = service_node.get("id")
    if not product or not service_id:
        return result

    records = {}
    cpe = cpe_for_service(service_node)
    if cpe:
        for rec in sources.nvd_search(cpe=cpe, results=NVD_RESULTS_PER_SERVICE,
                                      api_key=api_key) or []:
            records.setdefault(rec.get("cve_id"), rec)
    keyword = ("%s %s" % (product, version)).strip()
    for rec in sources.nvd_search(keyword=keyword, results=NVD_RESULTS_PER_SERVICE,
                                  api_key=api_key) or []:
        records.setdefault(rec.get("cve_id"), rec)

    matched = []
    for cve_id, rec in records.items():
        if not cve_id:
            continue
        why = product_match(product, version, rec)
        if why:
            matched.append((cve_id, rec, why))
    if not matched:
        return result

    epss = sources.epss_scores([m[0] for m in matched]) or {}
    kev = sources.kev_catalog() or {}

    for cve_id, rec, why in matched:
        score = epss.get(cve_id) or {}
        node_props = {
            "cvss": rec.get("cvss_score"),
            "severity": (rec.get("cvss_severity") or "unknown").lower(),
            "epss": score.get("epss"),
            "epss_percentile": score.get("percentile"),
            "kev": cve_id in kev,
            "published": rec.get("published"),
            "cwe": ", ".join(rec.get("cwes") or []),
            "description": _trim(rec.get("description")),
            "product_match": why,
        }
        node_props["priority"] = _priority(node_props)
        node_id = make_id("cve", cve_id)
        result["nodes"].append({
            "id": node_id,
            "type": "cve",
            "label": cve_id,
            "scope": service_node.get("scope", "unknown"),
            "props": node_props,
            "source_tool": SOURCE_TOOL,
        })
        result["edges"].append(
            {"source": node_id, "target": service_id, "rel": "affects"})
    return result


def enrich_graph(graph, api_key=None, min_cvss=0.0):
    """Collect CVE nodes/edges for every in-scope service in ``graph``.

    Returns merged {"nodes", "edges"} (not yet merged into the graph — call
    ``graph.merge(result)``). CVEs scoring below ``min_cvss`` are dropped
    (an unscored CVE counts as 0). A CVE hitting several services becomes one
    node with one ``affects`` edge per service.
    """
    min_cvss = float(min_cvss or 0.0)
    nodes = {}
    edges = []
    seen_edges = set()
    if hasattr(graph, "nodes_by_type"):
        services = graph.nodes_by_type("service")
    else:
        services = [n for n in (graph.get("nodes") or []) if n.get("type") == "service"]
    for service in services:
        if service.get("scope") == "out":
            continue  # scope is a hard boundary
        found = cve_nodes_for_service(service, api_key=api_key)
        keep = set()
        for node in found["nodes"]:
            if (node["props"].get("cvss") or 0.0) < min_cvss:
                continue
            keep.add(node["id"])
            existing = nodes.get(node["id"])
            if existing is None:
                nodes[node["id"]] = node
                continue
            # Same CVE via another service: keep both audit trails; an "in"
            # scope wins over "unknown".
            why = node["props"].get("product_match")
            prev = existing["props"].get("product_match") or ""
            if why and why not in prev:
                existing["props"]["product_match"] = (prev + "; " + why).strip("; ")
            if node.get("scope") == "in":
                existing["scope"] = "in"
        for edge in found["edges"]:
            key = (edge["source"], edge["target"], edge["rel"])
            if edge["source"] in keep and key not in seen_edges:
                seen_edges.add(key)
                edges.append(edge)
    for node in nodes.values():
        node["props"]["priority"] = _priority(node["props"])
    return {"nodes": list(nodes.values()), "edges": edges}

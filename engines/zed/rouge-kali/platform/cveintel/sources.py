"""Live vulnerability-data fetchers (NVD, EPSS, CISA KEV, OSV).

Every public function here is OFFLINE-SAFE: short timeout, all failures are
caught, an empty result is returned and a one-line note goes to stderr (and to
``LAST_ERRORS`` so callers can tell "nothing found" from "source unreachable").
Nothing in this module ever raises on a network problem.

Standard library only.
"""

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

USER_AGENT = "rouge-kali-cveintel"
TIMEOUT = 15

NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
EPSS_URL = "https://api.first.org/data/v1/epss"
KEV_URL = ("https://www.cisa.gov/sites/default/files/feeds/"
           "known_exploited_vulnerabilities.json")
OSV_URL = "https://api.osv.dev/v1/query"

# NVD public rate limits: 5 requests / 30s without a key, 50 / 30s with one.
NVD_DELAY_NO_KEY = 6.0
NVD_DELAY_WITH_KEY = 0.6
NVD_MAX_PAGE = 2000
NVD_MAX_DATE_RANGE_DAYS = 120  # API rejects wider pubStartDate/pubEndDate spans
EPSS_CHUNK = 80                # keep the query string well under URL limits

# Notes about failed fetches in this process: "<source>: <reason>".
LAST_ERRORS = []

_kev_cache = None       # dict once successfully fetched
_nvd_last_request = 0.0  # monotonic time of the last NVD request that got a reply


def _note(source, exc):
    msg = "%s: %s" % (source, exc)
    LAST_ERRORS.append(msg)
    sys.stderr.write("[cveintel] %s unreachable/failed - %s\n" % (source, exc))


def _http_json(url, headers=None, body=None):
    """GET (or POST when ``body`` is given) and decode a JSON response.

    Raises on failure; callers wrap this in try/except.
    """
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# NVD
# ---------------------------------------------------------------------------
def _nvd_date(value):
    """Normalise a date/datetime/ISO string to NVD's extended ISO-8601 form."""
    if isinstance(value, datetime):
        dt = value
    elif hasattr(value, "isoformat") and not isinstance(value, str):  # date
        dt = datetime(value.year, value.month, value.day)
    else:
        text = str(value).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _nvd_fmt(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _nvd_throttle(api_key):
    """Sleep just long enough to respect the NVD rate limit."""
    delay = NVD_DELAY_WITH_KEY if api_key else NVD_DELAY_NO_KEY
    if _nvd_last_request:
        wait = delay - (time.monotonic() - _nvd_last_request)
        if wait > 0:
            time.sleep(wait)


def _pick_cvss(metrics):
    """Return (score, severity) from an NVD ``metrics`` object, newest first."""
    for key in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        entries = metrics.get(key) or []
        if not entries:
            continue
        # Prefer NVD's own ("Primary") assessment over CNA-supplied ones.
        entries = sorted(entries, key=lambda m: m.get("type") != "Primary")
        entry = entries[0]
        data = entry.get("cvssData") or {}
        score = _to_float(data.get("baseScore"))
        # v2 keeps severity on the metric, v3+/v4 inside cvssData.
        severity = data.get("baseSeverity") or entry.get("baseSeverity")
        if score is not None:
            return score, (severity or "").upper() or None
    return None, None


def _nvd_cpe_matches(cve):
    """Flatten configurations -> list of vulnerable cpeMatch dicts."""
    out = []
    for config in cve.get("configurations") or []:
        for node in config.get("nodes") or []:
            for match in node.get("cpeMatch") or []:
                if not match.get("vulnerable", True) or not match.get("criteria"):
                    continue
                item = {"criteria": match["criteria"]}
                for key in ("versionStartIncluding", "versionStartExcluding",
                            "versionEndIncluding", "versionEndExcluding"):
                    if match.get(key):
                        item[key] = match[key]
                out.append(item)
    return out


def _normalize_nvd(item):
    cve = item.get("cve") or {}
    cve_id = cve.get("id")
    if not cve_id:
        return None
    description = ""
    for desc in cve.get("descriptions") or []:
        if desc.get("lang") == "en":
            description = desc.get("value") or ""
            break
    score, severity = _pick_cvss(cve.get("metrics") or {})
    cwes = []
    for weakness in cve.get("weaknesses") or []:
        for desc in weakness.get("description") or []:
            value = desc.get("value")
            if value and value.startswith("CWE-") and value not in cwes:
                cwes.append(value)
    refs = []
    for ref in cve.get("references") or []:
        url = ref.get("url")
        if url and url not in refs:
            refs.append(url)
    return {
        "cve_id": cve_id,
        "description": description,
        "cvss_score": score,
        "cvss_severity": severity,
        "published": cve.get("published"),
        "cwes": cwes,
        "refs": refs,
        # Extra (beyond the minimum): vulnerable CPE match criteria, used by
        # enrich.py for conservative product/version matching.
        "cpe_matches": _nvd_cpe_matches(cve),
    }


def nvd_search(keyword=None, cpe=None, pub_start=None, results=20, api_key=None):
    """Search the NVD CVE API 2.0.

    Args:
        keyword: free-text ``keywordSearch`` (all words must appear).
        cpe: a CPE 2.3 name for ``cpeName``.
        pub_start: date/datetime/ISO string; sets pubStartDate, with pubEndDate
            = min(now, start + 120 days) because NVD requires both and caps
            the span at 120 days.
        results: max number of CVEs to return (paged as needed).
        api_key: optional NVD API key (sent as the ``apiKey`` header).

    Returns a list of {cve_id, description, cvss_score, cvss_severity,
    published, cwes, refs, cpe_matches}. Empty list on any failure.
    """
    global _nvd_last_request
    out = []
    try:
        results = max(0, int(results))
        if results == 0 or not (keyword or cpe or pub_start):
            return out
        params = {}
        if keyword:
            params["keywordSearch"] = " ".join(str(keyword).split())
        if cpe:
            params["cpeName"] = cpe
        if pub_start:
            start = _nvd_date(pub_start)
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            end = min(now, start + timedelta(days=NVD_MAX_DATE_RANGE_DAYS))
            if end < start:
                return out
            params["pubStartDate"] = _nvd_fmt(start)
            params["pubEndDate"] = _nvd_fmt(end)
        headers = {"apiKey": api_key} if api_key else None

        start_index = 0
        while len(out) < results:
            params["resultsPerPage"] = min(results - len(out), NVD_MAX_PAGE)
            params["startIndex"] = start_index
            url = NVD_URL + "?" + urllib.parse.urlencode(params)
            _nvd_throttle(api_key)
            try:
                data = _http_json(url, headers=headers)
            except urllib.error.HTTPError:
                _nvd_last_request = time.monotonic()  # server answered: counts
                raise
            _nvd_last_request = time.monotonic()
            page = data.get("vulnerabilities") or []
            for item in page:
                norm = _normalize_nvd(item)
                if norm:
                    out.append(norm)
            start_index += len(page)
            total = data.get("totalResults") or 0
            if not page or start_index >= total:
                break
    except Exception as exc:  # offline-safe: never propagate
        _note("NVD", exc)
    return out[:results] if results else out


# ---------------------------------------------------------------------------
# EPSS
# ---------------------------------------------------------------------------
def epss_scores(cve_ids):
    """Return {cve_id: {"epss": float, "percentile": float}} from FIRST EPSS.

    CVEs without a score are simply absent. Empty dict on failure.
    """
    out = {}
    ids = sorted({str(c).strip().upper() for c in (cve_ids or []) if c})
    try:
        for i in range(0, len(ids), EPSS_CHUNK):
            chunk = ids[i:i + EPSS_CHUNK]
            url = EPSS_URL + "?" + urllib.parse.urlencode(
                {"cve": ",".join(chunk), "limit": len(chunk)})
            data = _http_json(url)
            for row in data.get("data") or []:
                cve_id = row.get("cve")
                if cve_id:
                    out[cve_id.upper()] = {
                        "epss": _to_float(row.get("epss")),
                        "percentile": _to_float(row.get("percentile")),
                    }
    except Exception as exc:
        _note("EPSS", exc)
    return out


# ---------------------------------------------------------------------------
# CISA KEV
# ---------------------------------------------------------------------------
def kev_catalog(refresh=False):
    """Return the CISA Known Exploited Vulnerabilities catalog as a dict.

    {cve_id: {"date_added", "name", "ransomware"}} — use ``cve_id in catalog``
    as the known-exploited test. Cached in memory for the life of the process
    (only successful fetches are cached). Empty dict on failure.
    """
    global _kev_cache
    if _kev_cache is not None and not refresh:
        return _kev_cache
    try:
        data = _http_json(KEV_URL)
        catalog = {}
        for vuln in data.get("vulnerabilities") or []:
            cve_id = vuln.get("cveID")
            if cve_id:
                catalog[cve_id.upper()] = {
                    "date_added": vuln.get("dateAdded"),
                    "name": vuln.get("vulnerabilityName"),
                    "ransomware": vuln.get("knownRansomwareCampaignUse"),
                }
        _kev_cache = catalog
        return catalog
    except Exception as exc:
        _note("CISA KEV", exc)
        return {}


# ---------------------------------------------------------------------------
# OSV
# ---------------------------------------------------------------------------
def osv_query(package=None, ecosystem=None, version=None):
    """Query OSV.dev for vulnerabilities in a package (optionally a version).

    Returns a list of {id, summary, severity, refs, aliases}; ``severity`` is
    the first severity score/vector OSV provides (or the database-specific
    label), else None. Empty list on failure.
    """
    out = []
    try:
        if not package:
            return out
        body = {"package": {"name": package}}
        if ecosystem:
            body["package"]["ecosystem"] = ecosystem
        if version:
            body["version"] = str(version)
        for _ in range(10):  # bounded pagination
            data = _http_json(OSV_URL, body=body)
            for vuln in data.get("vulns") or []:
                if not vuln.get("id"):
                    continue
                severity = None
                for sev in vuln.get("severity") or []:
                    if sev.get("score"):
                        severity = sev["score"]
                        break
                if severity is None:
                    severity = (vuln.get("database_specific") or {}).get("severity")
                summary = vuln.get("summary") or (vuln.get("details") or "")[:200]
                out.append({
                    "id": vuln["id"],
                    "summary": summary,
                    "severity": severity,
                    "refs": [r["url"] for r in vuln.get("references") or []
                             if r.get("url")],
                    "aliases": list(vuln.get("aliases") or []),
                })
            token = data.get("next_page_token")
            if not token:
                break
            body["page_token"] = token
    except Exception as exc:
        _note("OSV", exc)
    return out

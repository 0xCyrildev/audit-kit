"""Offline tests for cveintel — the network is never touched.

``sources.nvd_search`` / ``epss_scores`` / ``kev_catalog`` are replaced with
small fakes. Fixture ids use the obviously-synthetic CVE-0000-* range so no
real CVE record is asserted anywhere.

Run from platform/:  python3 -m unittest cveintel.test_cveintel
"""

import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

from streatham.cveintel import build, enrich, sources

KEV_ID = "CVE-0000-00001"      # in fake KEV, low EPSS      -> urgent
EPSS_ID = "CVE-0000-00002"     # not KEV, EPSS 0.9          -> urgent
NORMAL_ID = "CVE-0000-00003"   # not KEV, EPSS 0.01         -> normal
OTHER_ID = "CVE-0000-00004"    # different product          -> dropped
OLD_ID = "CVE-0000-00005"      # right product, wrong range -> dropped


def _rec(cve_id, desc, score, sev, cpe_matches=None):
    return {"cve_id": cve_id, "description": desc, "cvss_score": score,
            "cvss_severity": sev, "published": "2000-01-01T00:00:00.000",
            "cwes": ["CWE-000"], "refs": ["https://example.invalid/" + cve_id],
            "cpe_matches": cpe_matches or []}


FAKE_NVD = [
    _rec(KEV_ID, "Fixture: flaw in fakehttpd 1.2.3 request parsing.", 9.8, "CRITICAL"),
    _rec(EPSS_ID, "Fixture: memory issue. " + "x" * 600, 7.5, "HIGH",
         [{"criteria": "cpe:2.3:a:fakevendor:fakehttpd:*:*:*:*:*:*:*:*",
           "versionEndExcluding": "1.3.0"}]),
    _rec(NORMAL_ID, "Fixture: FakeHTTPd info leak.", 4.3, "MEDIUM"),
    _rec(OTHER_ID, "Fixture: bug in fakehttpdplus module 1.2.3.", 9.0, "CRITICAL"),
    _rec(OLD_ID, "Fixture: fakehttpd legacy bug.", 8.0, "HIGH",
         [{"criteria": "cpe:2.3:a:fakevendor:fakehttpd:*:*:*:*:*:*:*:*",
           "versionEndExcluding": "1.0.0"}]),
]
FAKE_EPSS = {KEV_ID: {"epss": 0.02, "percentile": 0.5},
             EPSS_ID: {"epss": 0.9, "percentile": 0.99},
             NORMAL_ID: {"epss": 0.01, "percentile": 0.2}}
FAKE_KEV = {KEV_ID: {"date_added": "2000-01-02", "name": "fixture", "ransomware": "Unknown"}}

SERVICE = {"id": "service:10.0.0.10:443", "type": "service",
           "label": "https / fakehttpd 1.2.3", "scope": "in",
           "props": {"port": 443, "product": "fakehttpd", "version": "1.2.3"},
           "source_tool": "nmap"}


class FakeSourcesCase(unittest.TestCase):
    def setUp(self):
        self.nvd_calls = []

        def fake_nvd(keyword=None, cpe=None, pub_start=None, results=20, api_key=None):
            self.nvd_calls.append({"keyword": keyword, "cpe": cpe, "api_key": api_key})
            return [dict(r) for r in FAKE_NVD]

        def fake_epss(cve_ids):
            return {c: FAKE_EPSS[c] for c in cve_ids if c in FAKE_EPSS}

        for name, fake in (("nvd_search", fake_nvd), ("epss_scores", fake_epss),
                           ("kev_catalog", lambda: FAKE_KEV)):
            patcher = mock.patch.object(sources, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        # Belt and braces: any real network attempt fails the test.
        blocker = mock.patch("urllib.request.urlopen",
                             side_effect=AssertionError("network used in test"))
        blocker.start()
        self.addCleanup(blocker.stop)


class TestCveNodesForService(FakeSourcesCase):
    def test_nodes_edges_and_priority(self):
        out = enrich.cve_nodes_for_service(SERVICE, api_key="k")
        by_id = {n["id"]: n for n in out["nodes"]}
        self.assertEqual(set(by_id), {"cve:" + KEV_ID, "cve:" + EPSS_ID,
                                      "cve:" + NORMAL_ID})
        self.assertEqual(self.nvd_calls[0]["keyword"], "fakehttpd 1.2.3")
        self.assertEqual(self.nvd_calls[0]["api_key"], "k")

        kev = by_id["cve:" + KEV_ID]
        self.assertEqual(kev["type"], "cve")
        self.assertEqual(kev["label"], KEV_ID)
        self.assertEqual(kev["scope"], "in")
        self.assertEqual(kev["source_tool"], "cveintel")
        p = kev["props"]
        self.assertEqual((p["cvss"], p["severity"], p["kev"]), (9.8, "critical", True))
        self.assertEqual((p["epss"], p["epss_percentile"]), (0.02, 0.5))
        self.assertEqual(p["cwe"], "CWE-000")
        self.assertEqual(p["priority"], "urgent")           # KEV
        self.assertIn("fakehttpd", p["product_match"])

        epss = by_id["cve:" + EPSS_ID]["props"]
        self.assertFalse(epss["kev"])
        self.assertEqual(epss["priority"], "urgent")        # EPSS >= 0.5
        self.assertIn("in-range", epss["product_match"])
        self.assertLessEqual(len(epss["description"]), enrich.DESCRIPTION_MAX)

        self.assertEqual(by_id["cve:" + NORMAL_ID]["props"]["priority"], "normal")

        self.assertEqual(len(out["edges"]), 3)
        for edge in out["edges"]:
            self.assertEqual(edge["rel"], "affects")
            self.assertEqual(edge["target"], SERVICE["id"])
            self.assertIn(edge["source"], by_id)

    def test_graph_merge_accepts_output(self):
        g = {"nodes": [dict(SERVICE)], "edges": []}
        out = enrich.cve_nodes_for_service(SERVICE)
        build.merge_into(g, out)
        build.merge_into(g, out)  # idempotent
        cves = [n for n in g["nodes"] if n["type"] == "cve"]
        self.assertEqual(len(cves), 3)
        self.assertEqual(len(g["edges"]), 3)
        affected = {e["source"] for e in g["edges"] if e["target"] == SERVICE["id"]}
        self.assertIn("cve:" + KEV_ID, affected)

    def test_out_of_scope_and_productless_services_yield_nothing(self):
        empty = {"nodes": [], "edges": []}
        self.assertEqual(enrich.cve_nodes_for_service(dict(SERVICE, scope="out")), empty)
        self.assertEqual(enrich.cve_nodes_for_service(dict(SERVICE, props={"port": 1})), empty)
        self.assertEqual(self.nvd_calls, [])

    def test_scanner_cpe_is_used(self):
        svc = dict(SERVICE, props=dict(SERVICE["props"],
                                       cpe="cpe:/a:fakevendor:fakehttpd:1.2.3"))
        enrich.cve_nodes_for_service(svc)
        self.assertEqual(self.nvd_calls[0]["cpe"],
                         "cpe:2.3:a:fakevendor:fakehttpd:1.2.3:*:*:*:*:*:*:*")
        self.assertIsNone(enrich.cpe_for_service(SERVICE))  # never guessed


class TestEnrichGraph(FakeSourcesCase):
    def _graph(self):
        return {"nodes": [dict(SERVICE),
                          dict(SERVICE, id="service:10.0.0.11:80"),
                          dict(SERVICE, id="service:198.51.100.7:443", scope="out")],
                "edges": []}

    def test_enrich_graph_produces_cve_nodes(self):
        g = self._graph()
        out = enrich.enrich_graph(g)
        self.assertEqual(len(out["nodes"]), 3)               # deduped across services
        self.assertEqual(len(out["edges"]), 6)               # 3 CVEs x 2 in-scope
        self.assertTrue(all(n["type"] == "cve" for n in out["nodes"]))
        self.assertFalse(any("198.51.100.7" in e["target"] for e in out["edges"]))
        prio = {n["label"]: n["props"]["priority"] for n in out["nodes"]}
        self.assertEqual(prio, {KEV_ID: "urgent", EPSS_ID: "urgent", NORMAL_ID: "normal"})
        build.merge_into(g, out)
        self.assertEqual(len([n for n in g["nodes"] if n["type"] == "cve"]), 3)

    def test_min_cvss_filters_nodes_and_edges(self):
        out = enrich.enrich_graph(self._graph(), min_cvss=7.0)
        self.assertEqual({n["label"] for n in out["nodes"]}, {KEV_ID, EPSS_ID})
        self.assertEqual(len(out["edges"]), 4)

    def test_build_rank_and_dry_run(self):
        out = enrich.enrich_graph(self._graph())
        self.assertEqual([n["label"] for n in build.rank(out["nodes"])],
                         [KEV_ID, EPSS_ID, NORMAL_ID])


class TestOffline(unittest.TestCase):
    """Real fetchers with a dead network: empty results, no exceptions."""

    def setUp(self):
        patcher = mock.patch("urllib.request.urlopen", side_effect=OSError("no network"))
        patcher.start()
        self.addCleanup(patcher.stop)
        err = mock.patch.object(sources.sys, "stderr", io.StringIO())
        err.start()
        self.addCleanup(err.stop)
        mock.patch.object(sources, "_kev_cache", None).start()
        self.addCleanup(mock.patch.stopall)
        del sources.LAST_ERRORS[:]

    def test_sources_return_empty(self):
        self.assertEqual(sources.nvd_search(keyword="fakehttpd"), [])
        self.assertEqual(sources.epss_scores([KEV_ID]), {})
        self.assertEqual(len(sources.kev_catalog()), 0)
        self.assertEqual(sources.osv_query(package="fakepkg", ecosystem="PyPI"), [])
        self.assertEqual(len(sources.LAST_ERRORS), 4)

    def test_build_reports_zero_cleanly(self):
        import json
        import tempfile
        path = os.path.join(tempfile.mkdtemp(prefix="cveintel_"), "graph.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"nodes": [dict(SERVICE)], "edges": []}, fh)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = build.main(["--graph", path, "--online"])
        self.assertEqual(rc, 0)
        self.assertIn("CVE", buf.getvalue())
        self.assertIn("0 CVEs (no network / sources unreachable)", buf.getvalue())


class TestParsing(unittest.TestCase):
    """Response normalisation against minimal synthetic API payloads."""

    def test_nvd_normalize(self):
        item = {"cve": {
            "id": KEV_ID, "published": "2000-01-01T00:00:00.000",
            "descriptions": [{"lang": "es", "value": "no"}, {"lang": "en", "value": "yes"}],
            "metrics": {"cvssMetricV2": [{"type": "Primary", "baseSeverity": "HIGH",
                                          "cvssData": {"baseScore": 7.5}}],
                        "cvssMetricV31": [
                            {"type": "Secondary", "cvssData": {"baseScore": 5.0, "baseSeverity": "MEDIUM"}},
                            {"type": "Primary", "cvssData": {"baseScore": 9.1, "baseSeverity": "CRITICAL"}}]},
            "weaknesses": [{"description": [{"lang": "en", "value": "CWE-000"},
                                            {"lang": "en", "value": "NVD-CWE-Other"}]}],
            "references": [{"url": "https://example.invalid/a"}],
            "configurations": [{"nodes": [{"cpeMatch": [
                {"vulnerable": True, "criteria": "cpe:2.3:a:v:p:*:*:*:*:*:*:*:*",
                 "versionEndExcluding": "2.0"},
                {"vulnerable": False, "criteria": "cpe:2.3:o:v:os:*:*:*:*:*:*:*:*"}]}]}]}}
        n = sources._normalize_nvd(item)
        self.assertEqual((n["cve_id"], n["description"]), (KEV_ID, "yes"))
        self.assertEqual((n["cvss_score"], n["cvss_severity"]), (9.1, "CRITICAL"))
        self.assertEqual(n["cwes"], ["CWE-000"])
        self.assertEqual(n["refs"], ["https://example.invalid/a"])
        self.assertEqual(len(n["cpe_matches"]), 1)

    def test_nvd_request_params_and_epss_parse(self):
        seen = []

        def fake_http(url, headers=None, body=None):
            seen.append((url, headers, body))
            if url.startswith(sources.EPSS_URL):
                return {"data": [{"cve": KEV_ID, "epss": "0.5", "percentile": "0.9"}]}
            if url == sources.OSV_URL:
                return {"vulns": [{"id": "FAKE-1", "summary": "s",
                                   "severity": [{"type": "CVSS_V3", "score": "vec"}],
                                   "references": [{"url": "https://example.invalid/o"}]}]}
            return {"totalResults": 0, "vulnerabilities": []}

        with mock.patch.object(sources, "_http_json", fake_http), \
                mock.patch.object(sources.time, "sleep", lambda s: None):
            sources.nvd_search(keyword="fakehttpd 1.2.3", cpe="cpe:2.3:a:v:p:1:*:*:*:*:*:*:*",
                               pub_start="2000-01-01", results=5, api_key="KEY")
            self.assertEqual(sources.epss_scores([KEV_ID]),
                             {KEV_ID: {"epss": 0.5, "percentile": 0.9}})
            osv = sources.osv_query(package="fakepkg", ecosystem="PyPI", version="1.0")
        url, headers, _ = seen[0]
        self.assertTrue(url.startswith(sources.NVD_URL + "?"))
        for part in ("keywordSearch=fakehttpd+1.2.3", "cpeName=cpe%3A2.3", "resultsPerPage=5",
                     "pubStartDate=2000-01-01T00%3A00%3A00.000Z", "pubEndDate=2000-04-30"):
            self.assertIn(part, url)
        self.assertEqual(headers, {"apiKey": "KEY"})
        self.assertEqual(seen[-1][2], {"package": {"name": "fakepkg", "ecosystem": "PyPI"},
                                       "version": "1.0"})
        self.assertEqual(osv[0]["id"], "FAKE-1")
        self.assertEqual(osv[0]["severity"], "vec")


if __name__ == "__main__":
    unittest.main()

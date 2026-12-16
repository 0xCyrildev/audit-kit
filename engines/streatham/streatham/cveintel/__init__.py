"""cveintel — CVE intelligence for an engagement graph.

Ported from the vendored Rogue Kali corpus (see knowledge/ATTRIBUTION.md). The
fetchers are offline-safe: they never raise, and return empty results with a
note when the network is unavailable. This module never queries the network on
its own; the caller must ask for it.


Pulls vulnerability data from public sources AT RUNTIME (nothing is hardcoded)
and maps it onto the whiteboard as ``cve`` nodes with ``affects`` edges to the
``service`` nodes they concern:

  * NVD CVE API 2.0   — CVE records, CVSS, CWE, references
  * FIRST EPSS        — exploit-prediction probability / percentile
  * CISA KEV          — known-exploited-vulnerabilities catalog
  * OSV.dev           — package/ecosystem vulnerability lookups

Modules:
  sources.py  offline-safe fetchers (never raise; empty result + stderr note)
  enrich.py   service node -> CVE nodes/edges, priority ranking
  build.py    graph enrichment over a plain graph JSON document; network access
              only with --online, and nothing is written without --write

Standard library only.
"""

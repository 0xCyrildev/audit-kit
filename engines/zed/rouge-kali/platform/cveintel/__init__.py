"""cveintel — live CVE intelligence for the engagement graph.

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
  build.py    CLI: ``python3 -m cveintel.build`` (dry-run unless --write)

Standard library only.
"""

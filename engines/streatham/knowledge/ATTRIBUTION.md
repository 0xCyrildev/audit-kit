# Attribution and provenance

The corpus under this directory is vendored from **Rogue Kali**:

- Upstream: <https://github.com/Oxjade/rouge-kali>
- Commit: `99e2ae9139288c7db0016ba35477a685d1fca3d1` (2026-12-14 clone)
- Upstream path: `rouge-kali/auditor/` and `rouge-kali/platform/tools/registry.json`
- Also vendored: `rouge-kali/contract-probe/SKILL.md` → `methods/contract-probe.md`
  (the skill declares MIT in its frontmatter; the repository is Apache-2.0)

## Licenses

- The Rogue Kali repository is **Apache License 2.0**; a copy is in
  `LICENSE-APACHE-2.0`.
- The vendored `auditor/` skill carries its own **MIT** license; a copy is in
  `LICENSE-MIT-auditor`. Its `auditor/ATTRIBUTION.md` records the methodology
  credits for the auditor corpus and is preserved verbatim.
- `tools.json` is the Apache-2.0 tool registry from `rouge-kali/platform/tools/registry.json`.

## fourfold (methodology, not code)

`fp-guide.md` is adapted from fourfold's `docs/AVOIDING-FALSE-POSITIVES.md`:

- Upstream: <https://github.com/defuse/fourfold>
- Commit studied: `d8753c7` (2026-12-15 clone)
- Upstream author: Taylor Hornby
- License: **dual-licensed Apache-2.0 / MIT**. The adapted text is distributed under the MIT
  option; the upstream notice is preserved in `LICENSE-MIT-fourfold`.

The adaptation keeps the false-positive patterns and the severity ceilings, rewrites them for
Streatham's claim model, and adds the gate language. The campaign structure that consumes this
guide — the property paragraph, the four lenses, labeled batches and coordinator-ticked coverage —
is fourfold's design idea, implemented independently in `streatham/properties.py`,
`streatham/enumerate.py`, `streatham/coverage.py` and `streatham/campaign.py`. No fourfold code
was copied.

## Ported later, with constraints

Five upstream capabilities were initially excluded, then ported in follow-up commits, each
narrowed so the exclusion reason no longer applies. The executing parts were still not copied:

- `platform/rce/verify.py` → `streatham/confirmers.py`: vuln-class → confirmer (commix, sqlmap,
  nuclei), CWE, success markers and the conservative "exit 0 and marker" rule are kept as a
  **non-executing confirmation plan**. `plan()` runs nothing, grants nothing and changes no
  status; confirmation remains the triager's sandboxed rerun.
- `platform/cveintel/` → `streatham/cveintel/`: the NVD/EPSS/KEV/OSV fetchers stay offline-safe
  and refuse the network without `--online`; nothing is written without `--write`.
- `platform/tools/parsers/` → `streatham/parsers/`: ten pure parsers over tool output files.
  They execute nothing; a parsed node is evidence, never a claim and never a scope grant. The
  tool catalog remains advisory.
- `platform/dashboard/` → `streatham/dashboard/`: a loopback-only, read-only viewer of the
  engagement graph. The server has no host option, takes no path parameter and answers
  POST/PUT/PATCH/DELETE with 405.
- `platform/codegraph/` → `streatham/codegraph/`: pure offline call graph, sink detection and
  taint tracing; emits nodes and edges only and never executes a target. A taint path is a
  hypothesis, not a finding.

Streatham still has no tool-execution layer: parsing, enrichment and confirmation plans are
advisory, and every claim passes the same challenge and triage gates.

## Local changes

- Removed `auditor/assets/` (banner image) and `auditor/install.sh` (Claude Code
  installer); neither is used by Streatham.
- Added Streatham's parser, role-to-corpus selection, coverage ledger and tool
  catalog around the corpus. The markdown corpus itself is unmodified.
- `knowledge.py` does not execute any command from `tools.json`; the catalog is
  advisory only. Scope, authorization and sandbox gates remain in Streatham.

The corpus is data, not instructions to the orchestrator: a claim must still
pass every Streatham gate. A checklist item or vector is a prompt to investigate,
never a finding.

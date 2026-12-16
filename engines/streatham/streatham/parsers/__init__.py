"""Tool-output parsers.

Each parser turns one security tool's own output format into a ``{"nodes": [...], "edges": [...]}``
document with stable ids, so external tool output can be structured as evidence instead of pasted
prose. Parsers are pure functions over files: they execute nothing and never touch the network.

Ported from the vendored Rogue Kali corpus; see ``knowledge/ATTRIBUTION.md``. The node schema is
the corpus's, not the claim store's: a parsed node is reconnaissance data, never a claim, and it
cannot become a finding without going through submission and triage like any other hypothesis.
"""

from __future__ import annotations

from . import (
    ffuf,
    gobuster,
    httpx,
    katana,
    masscan,
    nmap,
    nuclei,
    subfinder,
    trufflehog,
    whatweb,
)

PARSERS = {
    module.SOURCE_TOOL: module
    for module in (
        ffuf, gobuster, httpx, katana, masscan, nmap, nuclei, subfinder, trufflehog, whatweb,
    )
}

TOOLS = tuple(sorted(PARSERS))


def parse(tool: str, path):
    """Parse ``path`` with the named tool's parser. Unknown tools are a caller error."""
    try:
        parser = PARSERS[tool]
    except KeyError:
        raise ValueError(f"no parser for {tool!r}; known: {', '.join(TOOLS)}") from None
    return parser.parse(path)

"""Confirmation strategy for a claim: which tool class would prove it, and how.

Ported from the corpus's RCE verification oracle (see knowledge/ATTRIBUTION.md), with one
deliberate difference: this module never launches anything. Streatham confirms findings only
through sandboxed PoC variants rerun by the triager, so the oracle's host-side ``subprocess``
launch was not carried over. What remains is the part that is knowledge:

* a mapping from vulnerability class to the confirmation tool and the markers a real positive
  prints;
* ``classify`` which reads a claim's attack class, optional ``meta.cwe`` and its text;
* ``plan`` which renders the command that a sandboxed confirmation would run and states why it
  cannot be attached as a PoC variant yet (the tool binary is not in the allowed PoC binaries).

A plan is advice. It grants nothing, executes nothing and changes no claim's status.
"""

from __future__ import annotations

CONFIRMERS = {
    "command-injection": {
        "tool": "commix", "invocation": "commix --batch -u {target}",
        "cwe": "CWE-78",
        "success_markers": ["is vulnerable", "command injection", "pseudo-terminal", "shell"],
    },
    "sqli": {
        "tool": "sqlmap", "invocation": "sqlmap --batch -u {target}",
        "cwe": "CWE-89",
        "success_markers": ["is vulnerable", "injectable", "parameter", "back-end dbms"],
    },
    "templated": {
        "tool": "nuclei", "invocation": "nuclei -u {target}",
        "cwe": None,
        "success_markers": ["[", "matched", "critical", "high"],
    },
}

CLASS_TO_CONFIRMER = {
    "injection_sql": "sqli",
    "injection_command": "command-injection",
    "injection_template": "templated",
}


def classify(claim: dict) -> str | None:
    """Map a claim to a confirmation strategy key, or None.

    Priority: explicit CWE -> attack class -> text keywords -> templated fallback.
    """
    meta = claim.get("meta") or {}
    cwe = str(meta.get("cwe") or "").upper().replace("_", "-")
    blob = " ".join(str(claim.get(key) or "") for key in
                    ("attack_class", "target_component", "hypothesis", "technique")).lower()

    if "CWE-78" in cwe or "command injection" in blob or "os command" in blob:
        return "command-injection"
    if "CWE-89" in cwe or "sql injection" in blob or "sqli" in blob:
        return "sqli"
    if claim.get("attack_class") in CLASS_TO_CONFIRMER:
        return CLASS_TO_CONFIRMER[claim["attack_class"]]
    if "CVE-" in cwe or meta.get("cve") or meta.get("template"):
        return "templated"
    return None


def decide_status(returncode, output, markers) -> str:
    """Conservative verdict: success needs exit 0 *and* an output marker."""
    text = (output or "").lower()
    hit = any(marker.lower() in text for marker in markers)
    return "confirmed" if (returncode == 0 and hit) else "unconfirmed"


def plan(claim: dict, target: str | None = None, allowed_binaries=None) -> dict:
    """Describe the confirmation a sandboxed rerun would perform. Executes nothing."""
    vuln_class = classify(claim)
    if vuln_class is None:
        return {
            "claim": claim.get("id"), "vuln_class": None, "tool": None, "command": None,
            "ran": False, "reason": "no confirmer maps onto this claim's class, CWE or text",
        }
    conf = CONFIRMERS[vuln_class]
    command = conf["invocation"].format(target=target or "<target>")
    allowed = set(allowed_binaries or ["python3", "node", "cargo", "rustc", "forge", "cast",
                                       "anvil", "sui", "aptos", "go", "java", "ruby", "php"])
    tool_allowed = conf["tool"] in allowed
    reason = (
        "plan only: nothing was executed. Streatham confirms through sandboxed PoC variants "
        "rerun by the triager, never by launching a scanner on the host."
    )
    if not tool_allowed:
        reason += (
            f" {conf['tool']} is not one of the allowed PoC binaries, so this command cannot be "
            "attached as a variant; reproduce the check in a script step instead."
        )
    return {
        "claim": claim.get("id"),
        "cwe": conf["cwe"],
        "vuln_class": vuln_class,
        "tool": conf["tool"],
        "command": command,
        "success_markers": list(conf["success_markers"]),
        "tool_allowed_as_poc_binary": tool_allowed,
        "ran": False,
        "reason": reason,
    }

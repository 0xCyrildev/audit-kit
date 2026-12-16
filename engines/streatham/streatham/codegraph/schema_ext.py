"""codegraph schema extension — the extra graph vocabulary this layer emits.

This mirrors the style of ../CONTRACT.md Section 1 / core/schema.py: it names the
node types and edge relations the CODE-GRAPH layer adds on top of the shared
vocabulary, and it carries the SINK catalogs that drive sink/taint detection.

Design notes
------------
* The core ``Graph`` (core/graph.py) validates only that nodes carry an ``id`` and
  a ``type`` and that edges carry source/target/rel -- it does NOT restrict the
  set of types or rels. So these extra values merge cleanly without any change to
  core. (If core ever grows strict validation, append the EXTRA_* values below to
  core/schema.NODE_TYPES / EDGE_RELS.)
* ``vuln_class`` / ``cwe`` values are kept aligned with rce/verify.py ``classify()``
  so a finding emitted here routes to the right confirmation oracle:
    command-injection -> CWE-78 -> commix
    sqli              -> CWE-89 -> sqlmap
  and the code-injection / deserialization classes are carried for completeness.

Standard library only.
"""

# ---------------------------------------------------------------------------
# Node types this layer emits.
#   "source_function" already exists in core/schema.NODE_TYPES.
#   "sink" is new: a dangerous operation (RCE-class call site) in source code.
# ---------------------------------------------------------------------------
NODE_TYPES_EXT = [
    "source_function",   # a function/method parsed out of source code
    "sink",              # a dangerous call site (RCE-class) detected in source
]

# ---------------------------------------------------------------------------
# Edge relations this layer emits.
#   "calls"   : source_function -> source_function (call graph)
#   "reaches" : source_function/param -> sink (a code path that hits a sink)
# ("affects" (finding -> sink) is reused from core/schema.EDGE_RELS.)
# ---------------------------------------------------------------------------
EDGE_RELS_EXT = [
    "calls",
    "reaches",
]

# ---------------------------------------------------------------------------
# SINK catalog: language -> list of RCE-class sink descriptors.
#
# Each descriptor:
#   pattern      : dotted call target to match (e.g. "os.system"). A trailing
#                  ".*" means "any attribute under this module" (subprocess.*).
#   cwe          : CWE identifier string (matches rce/verify.py classify()).
#   label        : short human label for the sink node.
#   vuln_class   : one of command-injection / code-injection / deserialization,
#                  kept aligned with rce/verify.py classify().
#   requires_shell_true (optional): only a sink when the call passes shell=True.
# ---------------------------------------------------------------------------
SINKS = {
    "python": [
        # --- code injection (arbitrary Python / import) : CWE-94 ---
        {"pattern": "eval",         "cwe": "CWE-94", "label": "eval",
         "vuln_class": "code-injection"},
        {"pattern": "exec",         "cwe": "CWE-94", "label": "exec",
         "vuln_class": "code-injection"},
        {"pattern": "__import__",   "cwe": "CWE-94", "label": "__import__",
         "vuln_class": "code-injection"},

        # --- OS command injection : CWE-78 ---
        {"pattern": "os.system",    "cwe": "CWE-78", "label": "os.system",
         "vuln_class": "command-injection"},
        {"pattern": "os.popen",     "cwe": "CWE-78", "label": "os.popen",
         "vuln_class": "command-injection"},
        # subprocess.* is only a shell-injection sink when shell=True is passed.
        {"pattern": "subprocess.*", "cwe": "CWE-78", "label": "subprocess (shell=True)",
         "vuln_class": "command-injection", "requires_shell_true": True},

        # --- unsafe deserialization : CWE-502 ---
        {"pattern": "pickle.loads",  "cwe": "CWE-502", "label": "pickle.loads",
         "vuln_class": "deserialization"},
        {"pattern": "marshal.loads", "cwe": "CWE-502", "label": "marshal.loads",
         "vuln_class": "deserialization"},
        # yaml.load without a SafeLoader is unsafe; yaml.unsafe_load always is.
        {"pattern": "yaml.load",        "cwe": "CWE-502", "label": "yaml.load (unsafe)",
         "vuln_class": "deserialization"},
        {"pattern": "yaml.unsafe_load", "cwe": "CWE-502", "label": "yaml.unsafe_load",
         "vuln_class": "deserialization"},
    ],
}

# ---------------------------------------------------------------------------
# RUST sink catalog: maps a scanner-reported "risky surface" category to a
# sink descriptor. Keyed by the JSON array name in the audit-scan output
# (see auditor/tools/auditor-tools README "JSON schema").
#
# These are memory-/panic-/overflow-class sinks rather than web RCE, so their
# vuln_class values are their own; they still flow into the same graph.
# ---------------------------------------------------------------------------
RUST_SINKS = {
    "arithmetic_sites": {"cwe": "CWE-190", "label": "unchecked arithmetic",
                         "vuln_class": "integer-overflow"},
    "panic_sites":      {"cwe": "CWE-248", "label": "panic / unwrap",
                         "vuln_class": "denial-of-service"},
    "unsafe_blocks":    {"cwe": "CWE-119", "label": "unsafe block",
                         "vuln_class": "memory-safety"},
    "cpi_sites":        {"cwe": "CWE-829", "label": "cross-program invocation",
                         "vuln_class": "unverified-cpi"},
}

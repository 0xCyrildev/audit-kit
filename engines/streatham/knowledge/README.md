# Knowledge corpus

This directory is Streatham's security knowledge base. It is vendored from
[Rogue Kali](https://github.com/Oxjade/rouge-kali) under Apache-2.0 / MIT; see
[`ATTRIBUTION.md`](ATTRIBUTION.md) for the exact commit, paths and licenses.

What is here:

| Path | Contents |
|---|---|
| `auditor/checklists/` | 20 checklists, 1,346 verification items |
| `auditor/known-vectors/` | 131 attack vectors with verification procedures |
| `auditor/references/` | protocol methodologies, framework idioms, invariants, false-positive rules, report format |
| `auditor/docs/` | skill documentation, indexed as references |
| `methods/` | read-only structure-mapping method (`contract-probe`) |
| `auditor/templates/` | report, threat-model, context worksheet, PoC and patch templates |
| `auditor/discovery/` | file maps and grep commands |
| `auditor/OUTPUT-RULES.md` | severity scale, scope declaration, every-item-gets-a-verdict rule |
| `fp-guide.md` | false-positive discipline, adapted from fourfold (see `ATTRIBUTION.md`) |
| `tools.json` | 51-tool Kali registry (advisory only; not executed by the harness) |

## How Streatham uses it

`streatham/knowledge.py` parses the corpus without an LLM. It:

- extracts every checklist item and every vector, with severity and section;
- selects a small, role-relevant slice for each pass brief (not all 1,346 items);
- maps vectors to Streatham's controlled attack classes;
- offers a tool catalog filtered by role domain and safety flag;
- records a corpus digest at preflight; and
- builds a coverage plan so the report can say which selected items were cited
  by a claim, which were tested, and which were never touched.

A claim cites the corpus with two optional fields:

```json
{"checklist_items": ["BE-077", "SEC-001"], "vectors": [38, 1]}
```

Unknown references are refused when the store is connected to the knowledge
base. Citations are evidence of what was checked, not proof of a finding: the
triager still reruns the PoC, and a checklist item is never promoted to a
finding by itself.

## Adding material

Put new checklist files in `auditor/checklists/` using an `XX-name.md` name and
keep each item on one line as `- [ ] **ID-001**: text` or a table row
`| ID-001 | text | severity |`. Put vectors in `auditor/known-vectors/` with
YAML frontmatter (`id`, `title`, `severity`, `category`). Add the vector to
`INDEX.md` if you want load markers. Then restart Streatham; the corpus is
loaded and digested at preflight.

# Model blind-spot cases (plan R4-3 / D2)

34 hand-built PoCs (17 pairs) whose defect is known by construction and written
before any binary ran on them (`cases.py`). Each pair has a **direct** twin that
shows the defect in the plain form the rule documents and a **blind** twin that
hides it behind a helper, a wrapper or an alias. `run.py` reports, per kind and
language, how often the labelled rule reports the case. Fixtures are in
`fixtures/`; `results-frozen.*` is the released 1.5.7 build, `results-r4.*` this
branch (identical).

Result (both binaries): direct 14/17, blind 13/17. Of the 17 pairs, 14 are
informative (the direct twin is detected). Among those, **one** blind twin is
missed: `ts-rg02-blind` (the admin signs inside `asAdmin(builder)`, which takes
the method builder as an argument). The other 13 blind twins, including every
Solidity helper and alias, every Rust helper and wrapper, and the TypeScript
helpers for RG08, RG09 and RG11, are caught: the model reads through
single-file helpers well.

Three pairs are uninformative: `sol-rg06`, `rs-rg04`, `ts-rg04`. Their direct
twin is not reported, so the fixture does not meet the rule's documented trigger
(cause not diagnosed; for RG06 the rule targets a contract "under review", so
the minimal fixture probably does not mark the vault as one). They say nothing
about blind spots and are kept because dropping them would flatter the number.
The first run (`first-run-frozen.json`) used weaker RG04/RG06 fixtures that
also missed; they were rewritten to the doc examples once, and the second run
is the one in `results-*`. **No fixture was changed after seeing a blind twin's
result.**

Limits: 34 cases is a smoke set, not a recall estimate (Wilson 95% for 13/17 is
[0.53, 0.90]); cross-file helpers are not tested (the tool reads one file at a
time by design, so a helper in another file is a known, documented limit);
RG01, RG03 and RG10 are not covered; the labels are the author's.

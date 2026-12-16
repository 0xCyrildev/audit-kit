# toolsmith — per-tool skill generator (Rust)

Run on your Kali box, `toolsmith` turns **every installed security tool into a
documented, correctly-invoked member of the engagement**. It scans the machine,
reads each tool's own `--help` / man output (so it never invents flags), and
emits:

1. a **per-tool skill doc** (`generated-tools/<name>.md`) — synopsis, real key
   options, the engagement phase it belongs to, how it plugs into the whiteboard,
   and for GUI tools a **headless invocation** callout, and
2. **registry entries** (`registry.generated.json`) the orchestrator merges in,
   so newly-documented tools get picked automatically during a pentest.

It ships a curated catalog (~42 tools) across recon, web, exploit, password,
post, **reverse-engineering** and **forensics**, with accurate headless wiring
for the GUI/RE heavyweights:

| Tool | Driven headless via |
|---|---|
| Ghidra | `analyzeHeadless <proj> -import <bin> -postScript <script>` |
| Burp Suite | config/headless + Professional REST API (`127.0.0.1:1337`) |
| Wireshark | `tshark -r <pcap> -Y <filter> -T fields …` |
| OWASP ZAP | `zap.sh -cmd -quickurl <url> -quickout report.html` |
| radare2 / gdb | `r2 -A -q -c …` · `gdb --batch -ex …` |

plus objdump, readelf, strings, nm, ltrace, strace, binwalk, volatility3,
foremost, frida, apktool, jadx, and the CLI pentest tools.

## Build & run

```bash
cd rouge-kali/platform/toolsmith
cargo build --release

# generate docs + a registry from THIS box's installed tools
./target/release/toolsmith scan \
    --out ../generated-tools \
    --registry ../tools/registry.generated.json

# also document every other executable on PATH (no catalog entry)
./target/release/toolsmith scan --discover ...

./target/release/toolsmith list      # show the curated catalog
```

The orchestrator's `load_registry()` automatically merges
`tools/registry.generated.json` when present (the curated `registry.json` stays
authoritative — generated entries only fill gaps), so after a `scan` the newly
documented tools are available to the autonomous loop.

## Honest limits
- **GUI tools are wired to their headless/API modes, not click-automated.** Burp
  and Ghidra run through `analyzeHeadless` / the REST API — full GUI driving is
  out of scope.
- Docs are scaffolded from real help text (no invented flags). The "when/why"
  workflow narrative is best enriched by the agent afterwards, grounded in the
  scraped help.
- `scan` only probes `--help`/`--version`/man — it never executes a tool against
  a target. Missing tools get a doc marked "not installed"; nothing hangs
  (every probe is killed after `--timeout` seconds).

## Safety
`toolsmith` is read-only reconnaissance of your own toolbox: it runs each tool's
help/version/man, nothing else. It does not touch any target.

#!/usr/bin/env python3
"""formal - select and stage the formal-verification track for a target.

FVS (Beneficial-AI-Foundation/formal-verification-skills, local copy at
~/audit/fv-skills) provides two tracks:
  - auto (SWVF): Rust -> Aeneas extraction -> Lean statements -> checked proofs
  - crypto/paper: formalise a cryptographic construction or protocol paper in Lean

This stage never runs proofs. It inspects the target, decides which track is
eligible, and writes the ordered commands plus the scope file the owner agrees
to before proof work begins.

    python3 bin/formal_stage.py --target engagements/x/target --out engagements/x/formal
Exit codes: 0 plan written; 3 no formal track eligible.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HOME = Path.home()
FVS = HOME / "audit" / "fv-skills"
FVS_VERSION_FILE = FVS / "fv-skills" / "VERSION"

SKIP_DIRS = {
    ".git", "node_modules", "target", "out", "cache", "lib", "vendor", "dist", "build",
    ".venv", "venv", "__pycache__", ".next", "artifacts", "broadcast", "coverage",
    ".idea", ".vscode", ".formalising", "fv-plans",
}
MAX_SCAN = 20000

CRYPTO_MARKERS = ("EIP712", "signTypedData", "eth_signTypedData", "keccak256(", "ecdsa", "secp256k1")

AUTO_COMMANDS = [
    ("fvs:auto-init", "record the source revision, agreed scope and owner agreement"),
    ("fvs:auto-extract", "extract the recorded revision with FVS's Aeneas patches and record externals"),
    ("fvs:auto-top-specs", "author Lean statements for every public API item in scope; adversarial review; draft spec PR"),
    ("OWNER GATE", "owner reviews, marks ready and merges the spec pull request"),
    ("fvs:auto-execute", "prove the merged statements file by file; fresh-copy build check; draft proof PR"),
]
CRYPTO_COMMANDS = [
    ("fvs:crypto-plan", "author the next bounded executor plan for a topic, grounded in the paper KB"),
    ("fvs:crypto-eval", "evaluate the plan"),
    ("fvs:crypto-execute", "execute the plan in Lean"),
    ("fvs:crypto-review", "adversarial review of the produced artifacts"),
    ("fvs:crypto-followup", "fold the review back into the topic"),
]


def walk_files(root: Path):
    seen = 0
    for p in root.rglob("*"):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts[:-1]):
            continue
        if not p.is_file():
            continue
        seen += 1
        if seen > MAX_SCAN:
            return
        yield p


def scan(root: Path) -> dict:
    found = {"cargo": [], "anchor": [], "rs": 0, "papers": [], "crypto_hits": [], "web2": 0}
    for p in walk_files(root):
        name = p.name
        rel = str(p.relative_to(root))
        if name == "Cargo.toml":
            found["cargo"].append(rel)
        elif name == "Anchor.toml":
            found["anchor"].append(rel)
        elif p.suffix == ".rs":
            found["rs"] += 1
        elif p.suffix in {".pdf", ".tex"} or "whitepaper" in name.lower():
            found["papers"].append(rel)
        elif p.suffix in {".js", ".ts", ".tsx", ".jsx"}:
            found["web2"] += 1
        if p.suffix in {".rs", ".sol", ".js", ".ts", ".tsx", ".jsx", ".md", ".py"}:
            try:
                text = p.read_text(errors="replace")
            except OSError:
                continue
            for m in CRYPTO_MARKERS:
                if m in text:
                    found["crypto_hits"].append({"file": rel, "marker": m})
                    break
    found["crypto_hits"] = found["crypto_hits"][:50]
    return found


def build_plan(root: Path, out: Path) -> dict:
    found = scan(root)
    tracks = []
    notes = []

    rust = bool(found["cargo"]) or found["rs"] > 0
    if rust:
        why = f"{len(found['cargo'])} Cargo.toml, {found['rs']} .rs files"
        if found["anchor"]:
            notes.append(
                "Anchor/Solana crate detected: Aeneas supports a subset of Rust, and BPF/Solana "
                "crates often use unsupported features. Scope auto-init to pure-logic crates "
                "first; extraction feasibility is decided at fvs:auto-extract, not assumed.")
        tracks.append({
            "track": "auto",
            "why": why,
            "commands": [c for c, _ in AUTO_COMMANDS],
            "command_detail": [{"command": c, "purpose": d} for c, d in AUTO_COMMANDS],
            "preconditions": [
                "Owner agreement on scope, source revision and crates (recorded by fvs:auto-init).",
                "Rust toolchain plus FVS's Aeneas/Charon setup (see fv-skills/references/auto-setup.md).",
                "A git repository for the target revision (draft PRs or local branch handoff).",
            ],
        })

    crypto_eligible = bool(found["papers"]) or bool(found["crypto_hits"])
    if crypto_eligible:
        topic = "eip712" if any(h["marker"].startswith("EIP712") for h in found["crypto_hits"]) else "topic"
        why_bits = []
        if found["papers"]:
            why_bits.append(f"{len(found['papers'])} paper-like documents")
        if found["crypto_hits"]:
            why_bits.append(f"{len(found['crypto_hits'])} sources touching crypto primitives")
        tracks.append({
            "track": "crypto",
            "why": ", ".join(why_bits),
            "topic_hint": topic,
            "commands": [c for c, _ in CRYPTO_COMMANDS],
            "command_detail": [{"command": c, "purpose": d} for c, d in CRYPTO_COMMANDS],
            "preconditions": [
                "A source paper or specification for the construction (the KB grounding input).",
                "NotebookLM KB access for paper grounding (see fv-skills/workflows/crypto-plan.md).",
                "Lean 4 + lake toolchain (fv-skills/references/lake-build.md).",
            ],
        })

    plan = {
        "target": str(root),
        "out": str(out),
        "fvs_root": str(FVS),
        "fvs_version": FVS_VERSION_FILE.read_text().strip() if FVS_VERSION_FILE.is_file() else "unknown",
        "scan": {
            "cargo_manifests": found["cargo"][:20],
            "anchor_manifests": found["anchor"][:5],
            "rust_sources": found["rs"],
            "paper_documents": found["papers"][:20],
            "crypto_sources": found["crypto_hits"][:20],
            "web_sources": found["web2"],
        },
        "tracks": tracks,
        "notes": notes,
    }
    return plan


def write_outputs(plan: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "formal-plan.json").write_text(json.dumps(plan, indent=2) + "\n")

    scope = [
        "# Formal verification scope (owner agreement)",
        "",
        "Fill this in with the owner before running any FVS stage. A stored agreement is",
        "declared owner evidence, not proof acceptance.",
        "",
        f"- Target: `{plan['target']}`",
        "- Source revision (commit):",
        "- Crates / modules / features in scope:",
        "- Properties of interest (what must be proved):",
        "- Explicitly out of scope:",
        "- Owner agreement (name, date):",
        "",
        "Tracks selected: " + (", ".join(t["track"] for t in plan["tracks"]) or "(none)"),
        "",
    ]
    (out / "scope.md").write_text("\n".join(scope))

    lines = ["# Formal verification commands", ""]
    for t in plan["tracks"]:
        lines.append(f"## {t['track']} track - {t['why']}")
        lines.append("")
        lines.append("Run in order; each line is an FVS slash command from `~/audit/fv-skills`.")
        lines.append("")
        for item in t["command_detail"]:
            lines.append(f"1. `{item['command']}` - {item['purpose']}")
        lines.append("")
        lines.append("Preconditions:")
        for pre in t["preconditions"]:
            lines.append(f"- {pre}")
        lines.append("")
    if plan["notes"]:
        lines.append("Notes:")
        for n in plan["notes"]:
            lines.append(f"- {n}")
    (out / "commands.md").write_text("\n".join(lines) + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="formal_stage", description=__doc__)
    ap.add_argument("--target", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    root = Path(args.target).expanduser().resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    plan = build_plan(root, Path(args.out).expanduser())
    if not plan["tracks"]:
        print("no formal-verification track eligible (no Rust sources, no paper, no crypto markers)",
              file=sys.stderr)
        return 3
    write_outputs(plan, Path(args.out).expanduser())
    print(json.dumps({"tracks": [t["track"] for t in plan["tracks"]], "out": str(args.out)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

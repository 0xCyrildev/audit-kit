#!/usr/bin/env python3
"""Assemble the audit package for one commitment engagement.

Collects whatever exists in the engagement directory into one zip with a
stable layout, so the report, the submission write-ups, the PoCs, the frozen
manifests, the triage specs and the reproduction harness ship together.

    python3 bin/package_engagement.py --engagement ~/streatham/engagements/nexis \
        --out ~/nexis-report-and-pocs.zip
"""
from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

LAYOUT = [
    ("report.md", "report.md"),
    ("submission", "submission"),
    ("poc_src", "pocs"),
    ("poc_manifests", "manifests"),
    ("triage_specs", "triage_specs"),
    ("external_triage", "external_triage"),
    ("repro", "repro"),
    ("dashboard", "dashboard"),
]


def collect(engagement: Path, name: str) -> list:
    members = []
    for src, dest in LAYOUT:
        path = engagement / src
        if path.is_file():
            members.append((path, f"{name}/{dest}"))
        elif path.is_dir():
            for file in sorted(path.rglob("*")):
                if file.is_file() and "__pycache__" not in file.parts:
                    members.append((file, f"{name}/{dest}/{file.relative_to(path)}"))
    return members


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Package one engagement into a zip.")
    parser.add_argument("--engagement", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--name", default=None, help="top-level directory name in the zip")
    args = parser.parse_args(argv)

    engagement = Path(args.engagement).expanduser().resolve()
    if not engagement.is_dir():
        print(f"not a directory: {engagement}", file=sys.stderr)
        return 2
    name = args.name or engagement.name
    members = collect(engagement, name)
    if not members:
        print(f"nothing to package in {engagement} (looked for: "
              + ", ".join(src for src, _ in LAYOUT) + ")", file=sys.stderr)
        return 2

    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for file, arcname in members:
            archive.write(file, arcname)

    with zipfile.ZipFile(out) as archive:
        bad = archive.testzip()
        if bad is not None:
            print(f"corrupt archive member: {bad}", file=sys.stderr)
            return 1
    print(f"packaged {len(members)} files into {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

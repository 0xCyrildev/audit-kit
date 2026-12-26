#!/usr/bin/env python3
"""End-to-end run of the frozen binary over every pinned corpus.

Measures, per corpus: files read, suites, tests, parse errors (unreadable
files), findings per rule and severity, wall time, and (where psutil is
available) peak RSS. It does not label anything: this is not precision.

The Solidity corpora come from eval/corpus.json and are fetched by eval/fetch.sh.
This script does not fetch. A corpus with `only_new_vs` is measured over the
files eval/corpus.py selects, not over the whole checkout.

Usage:
  e2e.py BINARY OUT.json OUT.md [--check]
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eval"))
import corpus  # noqa: E402

try:
    import psutil  # type: ignore

    HAVE_PSUTIL = True
except Exception:  # noqa: BLE001
    HAVE_PSUTIL = False


def measure(binary: str, name: str) -> dict:
    pins = corpus.pins()[name]
    # A corpus with `only_new_vs` counts only the files that do not exist in
    # the named base corpus (eval/corpus.py). Passing the whole directory here
    # counted every file at the commit instead (M1 lesson 3).
    if pins.get("only_new_vs"):
        paths = corpus.files(name)
    else:
        paths = [pins["path"]]
    cmd = [binary, "check", *paths, "--no-declaration", "--no-config", "--format", "json", "--fail-on", "never"]
    t0 = time.perf_counter()
    peak = None
    if HAVE_PSUTIL:
        import threading

        proc = subprocess.Popen(cmd, cwd=corpus.directory(name), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        peak_val = [0]

        def sample() -> None:
            while proc.poll() is None:
                try:
                    peak_val[0] = max(peak_val[0], psutil.Process(proc.pid).memory_info().rss)
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.02)

        thread = threading.Thread(target=sample)
        thread.start()
        out, err = proc.communicate()
        thread.join()
        code = proc.returncode
        peak = peak_val[0]
    else:
        out = subprocess.run(cmd, cwd=corpus.directory(name), capture_output=True)
        err = out.stderr
        code = out.returncode
    elapsed = round(time.perf_counter() - t0, 3)
    report = json.loads(out.decode("utf-8"))
    by_rule: dict = {}
    for f in report["findings"]:
        row = by_rule.setdefault(f["rule"], {"error": 0, "warn": 0, "note": 0})
        row[f["severity"]] += 1
    return {
        "corpus": name,
        "commit": pins["commit"],
        "license": pins["license"],
        "exit": code,
        "seconds": elapsed,
        "peak_rss_bytes": peak,
        "files": report["summary"]["files"],
        "suites": report["summary"]["suites"],
        "tests": report["summary"]["tests"],
        "parse_errors": len(report["parse_errors"]),
        "findings": len(report["findings"]),
        "by_rule": dict(sorted(by_rule.items())),
        "stderr_tail": err.decode(errors="replace")[-400:],
    }


def solana_pins() -> dict:
    path = ROOT / "eval" / "solana-poc-v6" / "corpus.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("corpora", {})


def measure_dir(binary: str, cwd: Path, args: list[str]) -> dict:
    cmd = [binary, "check", *args, "--no-declaration", "--no-config", "--format", "json", "--fail-on", "never"]
    t0 = time.perf_counter()
    out = subprocess.run(cmd, cwd=cwd, capture_output=True)
    elapsed = round(time.perf_counter() - t0, 3)
    if out.returncode not in (0, 1, 2):
        raise RuntimeError(f"{cwd}: exit {out.returncode}: {out.stderr.decode(errors='replace')[-300:]}")
    try:
        report = json.loads(out.stdout.decode("utf-8"))
    except Exception:  # noqa: BLE001
        return {"exit": out.returncode, "seconds": elapsed, "files": 0, "suites": 0, "tests": 0, "parse_errors": 0, "findings": 0, "by_rule": {}}
    by_rule: dict = {}
    for f in report["findings"]:
        row = by_rule.setdefault(f["rule"], {"error": 0, "warn": 0, "note": 0})
        row[f["severity"]] += 1
    return {
        "exit": out.returncode,
        "seconds": elapsed,
        "files": report["summary"]["files"],
        "suites": report["summary"]["suites"],
        "tests": report["summary"]["tests"],
        "parse_errors": len(report["parse_errors"]),
        "findings": len(report["findings"]),
        "by_rule": dict(sorted(by_rule.items())),
    }


def measure_solana(binary: str) -> list[dict]:
    rows = []
    for name, pin in sorted(solana_pins().items()):
        d = ROOT / pin["dir"]
        if not d.is_dir():
            continue
        row = measure_dir(binary, d, list(pin.get("paths", ["."])))
        rows.append({"corpus": name, "commit": pin["commit"], "license": pin["license"], **row})
    return rows


def main(argv: list[str]) -> int:
    if len(argv) not in (4, 5):
        print(__doc__, file=sys.stderr)
        return 2
    binary = str(Path(argv[1]).resolve())
    import hashlib

    result = {
        "binary_sha256": hashlib.sha256(Path(binary).read_bytes()).hexdigest(),
        "corpora": [measure(binary, n) for n in corpus.pins()],
        "solana": measure_solana(binary),
    }
    text = json.dumps(result, indent=2) + "\n"
    if len(argv) == 5 and argv[4] == "--check":
        committed = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
        # Timing and memory are host-specific; compare the counts.
        def counts(r):
            def row(c):
                return (c["corpus"], c["files"], c["suites"], c["tests"], c["parse_errors"], c["findings"], c["by_rule"])
            return ([row(c) for c in r["corpora"]], [row(c) for c in r.get("solana", [])])

        if counts(json.loads(text)) != counts(committed):
            print("MISMATCH: corpus counts differ", file=sys.stderr)
            return 1
        print("e2e counts reproduce the committed result")
        return 0
    Path(argv[2]).write_text(text, encoding="utf-8", newline="\n")
    Path(argv[3]).write_text(markdown(result), encoding="utf-8", newline="\n")
    for c in result["corpora"]:
        print(f"{c['corpus']}: {c['files']} files, {c['tests']} tests, {c['findings']} findings, {c['seconds']}s")
    return 0


def markdown(result: dict) -> str:
    out = [
        "# End-to-end corpus run",
        "",
        f"Binary sha256 `{result['binary_sha256']}`. Not a precision measurement.",
        "",
        "| Corpus | files | suites | tests | parse errors | findings | seconds | peak RSS |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for c in result["corpora"]:
        rss = "-" if c["peak_rss_bytes"] is None else f"{c['peak_rss_bytes'] / 1e6:.1f} MB"
        out.append(
            f"| {c['corpus']} | {c['files']} | {c['suites']} | {c['tests']} | {c['parse_errors']} | "
            f"{c['findings']} | {c['seconds']} | {rss} |"
        )
    out += ["", "## Findings per rule", "", "| Corpus | Rule | error | warn | note |", "|---|---|---:|---:|---:|"]
    for c in result["corpora"]:
        for rule, row in c["by_rule"].items():
            out.append(f"| {c['corpus']} | {rule} | {row['error']} | {row['warn']} | {row['note']} |")
    sol = result.get("solana", [])
    if sol:
        out += ["", "## Solana sources (eval/solana-poc-v6)", "", "| Source | files | suites | tests | parse errors | findings |", "|---|---:|---:|---:|---:|---:|"]
        for c in sol:
            out.append(f"| {c['corpus']} | {c['files']} | {c['suites']} | {c['tests']} | {c['parse_errors']} | {c['findings']} |")
        out += ["", "### Solana findings per rule", "", "| Source | Rule | error | warn | note |", "|---|---|---:|---:|---:|"]
        for c in sol:
            for rule, row in c["by_rule"].items():
                out.append(f"| {c['corpus']} | {rule} | {row['error']} | {row['warn']} | {row['note']} |")
    out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    sys.exit(main(sys.argv))

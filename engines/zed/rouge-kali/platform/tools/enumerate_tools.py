#!/usr/bin/env python3
"""Enumerate the Kali tools declared in registry.json.

Uses shutil.which (and, when available, `dpkg -l`) to work out which tool
binaries are installed on this box, prints an installed/missing summary grouped
by category, and writes an inventory JSON next to this script.

Standard library only.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REGISTRY_PATH = os.path.join(HERE, "registry.json")
DEFAULT_OUT = os.path.join(HERE, "tools_inventory.json")


def load_registry(path):
    with open(path, "r") as fh:
        data = json.load(fh)
    return data.get("tools", [])


def dpkg_packages():
    """Return a set of installed package names from `dpkg -l`, or empty set.

    Best-effort only; absent/failing dpkg (e.g. non-Debian hosts) yields an
    empty set and the scan falls back to shutil.which alone.
    """
    if shutil.which("dpkg") is None:
        return set()
    try:
        out = subprocess.run(
            ["dpkg", "-l"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=15,
        ).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return set()
    pkgs = set()
    for line in out.splitlines():
        parts = line.split()
        # Lines look like: "ii  nmap  7.94  amd64  ..."
        if len(parts) >= 2 and parts[0] == "ii":
            name = parts[1].split(":")[0]  # strip :arch suffix
            pkgs.add(name)
    return pkgs


def build_inventory(tools, dpkg_pkgs):
    inventory = []
    for tool in tools:
        name = tool.get("name")
        binary = tool.get("binary", name)
        path = shutil.which(binary)
        installed = path is not None
        # Fall back to dpkg knowledge if the binary isn't on PATH.
        if not installed and binary in dpkg_pkgs:
            installed = True
        inventory.append({
            "name": name,
            "binary": binary,
            "category": tool.get("category"),
            "installed": installed,
            "path": path,
        })
    return inventory


def print_summary(inventory):
    by_cat = {}
    for item in inventory:
        by_cat.setdefault(item["category"], []).append(item)

    total = len(inventory)
    total_installed = sum(1 for i in inventory if i["installed"])

    for cat in sorted(by_cat):
        items = sorted(by_cat[cat], key=lambda i: i["name"])
        ins = [i for i in items if i["installed"]]
        miss = [i for i in items if not i["installed"]]
        print("[%s]  %d/%d installed" % (cat, len(ins), len(items)))
        for i in items:
            mark = "+" if i["installed"] else "-"
            where = i["path"] if i["installed"] else "missing"
            print("    %s %-16s %s" % (mark, i["name"], where))
        print("")

    print("TOTAL: %d/%d tools installed" % (total_installed, total))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--registry", default=REGISTRY_PATH,
        help="path to registry.json (default: %(default)s)")
    parser.add_argument(
        "--out", default=DEFAULT_OUT,
        help="path to write inventory JSON (default: %(default)s)")
    parser.add_argument(
        "--no-dpkg", action="store_true",
        help="skip the optional dpkg -l scan")
    args = parser.parse_args(argv)

    tools = load_registry(args.registry)
    dpkg_pkgs = set() if args.no_dpkg else dpkg_packages()
    inventory = build_inventory(tools, dpkg_pkgs)

    print_summary(inventory)

    with open(args.out, "w") as fh:
        json.dump(inventory, fh, indent=2)
    print("\nWrote inventory: %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

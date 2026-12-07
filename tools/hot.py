"""Rank a multi-module Stalker census: "module:rva" -> count -> function name.

    ./runtime/python.exe tools/hot.py <jsonl> [--top 30] [--module NAME]
                                             [--between LO HI] [--all]

The census keys totals by module so one run covers NMTLib, hw_nmtlib_core and
moi_lib.  Names come from the NMTLib corpus; the other two have no symbols, so
their rows print the address and the count, which is enough to pick the function
to decompile next.
"""
import argparse
import json
import pathlib
import sys

CORPUS = pathlib.Path(r"D:\工具\rea-moi\nmt-decomp\functions")
NAME_LINE = "// name: "


def name_of(rva):
    path = CORPUS / ("0x18%07x.c" % rva)
    if not path.exists():
        return "?"
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for _ in range(3):
                line = handle.readline()
                if line.startswith(NAME_LINE):
                    return line[len(NAME_LINE):].strip()
    except OSError:
        return "?"
    return "?"


def load(path):
    totals = {}
    ranges = []
    for line in open(path, encoding="utf-8", errors="ignore"):
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        kind = rec.get("kind")
        if kind == "range":
            ranges.append(rec)
        elif kind == "summary":
            for key, count in (rec.get("totals") or {}).items():
                # The first census was NMTLib-only and keyed bare rvas; the
                # multi-module one keys "module:rva".  Accept both so an older log
                # stays readable.
                if ":" not in key:
                    # The first census was NMTLib-only and keyed bare *decimal*
                    # rvas; the multi-module one keys "module:hex-rva".
                    key = "NMTLib.dll:%x" % int(key)
                totals[key] = count  # cumulative: last record wins
    return totals, ranges


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log")
    ap.add_argument("--top", type=int, default=30)
    ap.add_argument("--module")
    ap.add_argument("--between", nargs=2, type=int, metavar=("LO", "HI"))
    ap.add_argument("--all", action="store_true", help="every module, not just the first")
    ns = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    totals, ranges = load(ns.log)
    if not totals:
        print("no summary record -- was the census script loaded?")
        return 1
    print("%d modules censused: %s"
          % (len(ranges), ", ".join("%s (%d targets)" % (r["name"], 0) for r in ranges)) or "-")
    for r in ranges:
        print("   %-24s base %-12s size %d" % (r["name"], r["base"], r["size"]))

    by_module = {}
    for key, count in totals.items():
        module, _, rva = key.partition(":")
        by_module.setdefault(module, []).append((int(rva, 16), count))

    modules = [ns.module] if ns.module else sorted(by_module)
    for module in modules:
        rows = sorted(by_module.get(module, []), key=lambda kv: -kv[1])
        if ns.between:
            low, high = ns.between
            rows = [(rva, c) for rva, c in rows if low <= c <= high]
        print("\n=== %s : %d distinct targets, %d calls ===%s"
              % (module, len(by_module.get(module, [])), sum(c for _, c in by_module.get(module, [])),
                 "" if ns.all else "  (top %d)" % ns.top))
        print("%8s  %-12s %s" % ("calls", "rva", "function"))
        for rva, count in rows[:ns.top]:
            print("%8d  0x%-10x %s" % (count, rva, name_of(rva) if module.startswith("NMTLib") else ""))
        if not ns.all:
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())

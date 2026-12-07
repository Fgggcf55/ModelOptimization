"""Group the captured nodes by tree object, using the rdx key already in the log.

    ./runtime/python.exe tools/tree_by_key.py [jsonl]

In SubdivideToTolerances(this, tree, node) the rdx argument is the tree object and is
constant for a whole tree, and round 1's log recorded rdx on every record.  That makes
it an exact grouping key with no new capture -- unlike tree_group.py's containment
heuristic, which has to guess which rectangle is a root.

Per tree this prints the extent of the union of its nodes, how many nodes it holds, and
how many distinct u boundaries appear.  Comparing those against the per-face polygon
counts from tools/uv_check.py is the last step to "n per face".
"""
import collections
import json
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "tests/_scratch/_out/frida_hull4_12g.jsonl"


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    trees = collections.defaultdict(set)
    for line in open(path, encoding="utf-8", errors="ignore"):
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("kind") != "call" or rec.get("tag") != "SubdivideToTolerances":
            continue
        uv = rec.get("uv")
        if not uv:
            continue
        trees[rec["regs"]["rdx"]].add(tuple(round(float(v), 6) for v in uv))

    print("%s: %d tree objects" % (path, len(trees)))
    print("\n%-14s %5s %10s %10s %6s %6s %5s"
          % ("tree(rdx)", "nodes", "u lo", "u hi", "v lo", "v hi", "u bnd"))
    for tree, extents in sorted(trees.items(), key=lambda kv: -len(kv[1])):
        lo = min(e[0] for e in extents)
        hi = max(e[2] for e in extents)
        vlo = min(e[1] for e in extents)
        vhi = max(e[3] for e in extents)
        us = {round(e[0], 5) for e in extents} | {round(e[2], 5) for e in extents}
        print("%-14s %5d %10.4f %10.4f %6.4f %6.4f %5d"
              % (tree, len(extents), lo, hi, vlo, vhi, len(us)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

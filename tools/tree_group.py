"""Group the captured k-d tree nodes into trees, without a run.

    ./runtime/python.exe tools/tree_group.py [jsonl]

Round 1 captured 3,131 node uv rectangles from IwSurfaceCache::SubdivideToTolerances
and never grouped them, so they could not be matched against "face 15 has 7
columns".  The grouping key is containment: a tree's root is a rectangle that no
other rectangle strictly contains, and every node of that tree lies inside it.

If the roots come out at the parameter bounds measured from the same faces
([0,1] for most, [0, 0.5079] and [0.5079, 1] for the 13/14 and 18/19 pairs), then
this offline grouping is enough to attach a face index to every node -- and the next
run only needs to confirm it rather than discover it.
"""
import collections
import json
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "tests/_scratch/_out/frida_hull4_12g.jsonl"


def load(path):
    seen = {}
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
        seen[rec["regs"]["r8"]] = tuple(round(float(v), 6) for v in uv)
    return seen


def contains(outer, inner, tol=1e-6):
    return (outer[0] - tol <= inner[0] and inner[2] <= outer[2] + tol
            and outer[1] - tol <= inner[1] and inner[3] <= outer[3] + tol)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    nodes = load(path)
    print("%d distinct nodes" % len(nodes))
    extent_counts = collections.Counter(nodes.values())
    print("%d distinct extents" % len(extent_counts))

    extents = sorted(extent_counts, key=lambda e: -(e[2] - e[0]) * (e[3] - e[1]))
    roots = []
    for extent in extents:
        if not any(contains(r, extent) and r != extent for r in roots):
            roots.append(extent)
    print("\n%d maximal extents (tree roots):" % len(roots))
    for root in roots[:24]:
        inside = sum(n for e, n in extent_counts.items() if contains(root, e))
        us = sorted({round(e[0], 4) for e in extent_counts if contains(root, e)}
                    | {round(e[2], 4) for e in extent_counts if contains(root, e)})
        print("  u[%.4f,%.4f] v[%.4f,%.4f]  nodes %4d  u boundaries %3d"
              % (root[0], root[2], root[1], root[3], inside, len(us)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

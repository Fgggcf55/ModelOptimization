"""Every hole's own centre lines, and how many whole holes each one pierces.

Section 36.6 measured what the reference's fourteen lines cover.  This asks the
question the other way round: take every cut a hole can offer *from its own
edges* (a lens gives vertical cuts from its two arcs, a rounded rectangle gives
a vertical cut from its horizontal sides and a horizontal cut from its vertical
sides), and count how many whole rings of the untouched face each line splits.
If the reference's nine "two-hole" verticals are exactly the two-hole positions,
the selection key is coverage, not length and not position.

Read-only.

    python tests/_scratch/pierce_count.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

import arc_recursion as ar  # noqa: E402
import primal_recursion as pr  # noqa: E402
from cut_model import HORIZONTALS, VERTICALS  # noqa: E402

REF_V = sorted({u for u, _, _ in VERTICALS})
REF_H = sorted({v for v, _, _ in HORIZONTALS})


def near(v, want, tol=0.06):
    return any(abs(v - w) < tol for w in want)


def main():
    region = ar.load(288)
    seen = {}
    for ri, ring in enumerate(region):
        if ri == 0:
            continue
        for i, j, e, span, cuttable in ar.runs(ring):
            if not cuttable:
                continue
            n = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            if abs(n[0]) < 1e-6:
                axis, pos = "V", float(e["mid"][0])
            elif abs(n[1]) < 1e-6:
                axis, pos = "H", float(e["mid"][1])
            else:
                continue
            key = (axis, round(pos, 2))
            seen.setdefault(key, set()).add(ri)
    rows = []
    for (axis, pos), owners in seen.items():
        m = np.array([pos, 0.0]) if axis == "V" else np.array([0.0, pos])
        d = np.array([0.0, 1.0]) if axis == "V" else np.array([1.0, 0.0])
        pierced = []
        for ri, ring in enumerate(region):
            chains, _ = pr.chains_of(ring, m, d)
            if chains and ri != 0:
                pierced.append(ri)
        rows.append((axis, pos, len(pierced), pierced, sorted(owners)))
    rows.sort(key=lambda r: (r[0] != "V", -r[2], r[1]))
    print("%-2s %9s %6s  %-28s %-18s %s"
          % ("ax", "pos", "holes", "pierced rings", "offered by", "in reference"))
    for axis, pos, n, pierced, owners in rows:
        want = REF_V if axis == "V" else REF_H
        print("%-2s %9.2f %6d  %-28s %-18s %s"
              % (axis, pos, n, pierced, owners, "yes" if near(pos, want) else "no"))

    print("\nvertical positions piercing two holes:")
    two = sorted(p for a, p, n, _, _ in rows if a == "V" and n >= 2)
    print("  ours      %s" % [round(p, 1) for p in two])
    print("  reference %s" % [round(w, 1) for w in REF_V])
    print("  match %d/%d ; reference not two-hole: %s"
          % (sum(1 for w in REF_V if any(abs(w - p) < 0.06 for p in two)),
             len(REF_V),
             [round(w, 1) for w in REF_V if not any(abs(w - p) < 0.06 for p in two)]))
    print("  two-hole positions the reference does not use: %s"
          % [round(p, 1) for p in two if not near(p, REF_V)])


if __name__ == "__main__":
    main()

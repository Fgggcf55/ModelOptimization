"""Face 42's openings, band by band: what sits where, and who cuts whom.

Forty-six rings on this face; the rows that the reference uses are 11.5, 46.85,
51.6 and 56.34, and each of them covers only part of the width.  Before deciding
that a row "spans a range", print the openings grouped by band and their u
extents -- whether a row's range is a property of the row or of the openings it
closes is a question about these numbers.

    python tests/_scratch/diag42_holes.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import other_faces as O  # noqa: E402
from forgebridge import paving  # noqa: E402


def main():
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 42
    region = ar.load(index)
    boxes = paving.openings(region)
    print("face %d  %d openings" % (index, len(boxes)))
    bands = {}
    for o in boxes:
        key = round(0.5 * (o["v0"] + o["v1"]), 1)
        bands.setdefault(key, []).append(o)
    for v in sorted(bands):
        group = sorted(bands[v], key=lambda o: o["u0"])
        w = [round(o["u1"] - o["u0"], 2) for o in group]
        h = [round(o["v1"] - o["v0"], 2) for o in group]
        print("\nband v=%.2f  %d openings  size %.2f x %.2f"
              % (v, len(group), max(w), max(h)))
        print("  " + " ".join("%.1f-%.1f" % (o["u0"], o["u1"]) for o in group))
    region, cells, cols, rows_ = None, None, None, None
    import cross_row as CR
    region, cells, cols, rows_ = CR.reference(index)
    print("\nverticals %s" % " ".join("%.2f" % c for c in cols))
    print("rows      %s" % " ".join("%.2f" % r for r in rows_))


if __name__ == "__main__":
    main()

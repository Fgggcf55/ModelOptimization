"""The second branch, checked on face 288 without asking MoI anything.

Section 60.6 found it on the seven-slot face: one slot has no vertical through
it, and the row appears over that slot's column and nowhere else.  If that is the
rule, face 288 has to obey it -- the reference uses only twelve verticals for
eleven upper-band openings and thirteen lower ones, so some openings are crossed
and some are not, and the ones that are not should be exactly the ones whose
column carries a row.

Three things are computed here, all from geometry:

  * every opening, and whether any reference vertical passes through its interior
  * the columns of the ones that no vertical passes through
  * the row segments the reference actually has, read off its own 18 boxes

    ./runtime/python.exe tests/_scratch/row_owner.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import line_class as lc     # noqa: E402
import replay as rp         # noqa: E402
import arc_recursion as ar  # noqa: E402

EPS = 1e-6


def ref_rows(boxes):
    """Row segments in the reference: a v that two boxes share over one u-span."""
    seen = {}
    for b in boxes:
        for v in (b[2], b[3]):
            seen.setdefault(round(v, 1), set()).add((round(b[0], 1), round(b[1], 1)))
    out = []
    for v, spans in sorted(seen.items()):
        if v <= 1.6 or v >= 74.9:
            continue
        out.append((v, sorted(spans)))
    return out


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    want = rp.ref_boxes()
    verts = sorted(u for u, a in rp.REF_ORDER if a == "V")
    print("reference verticals: %s" % " ".join("%.1f" % u for u in verts))

    print("\nrows the reference actually has:")
    for v, spans in ref_rows(want):
        print("  v %.1f over %s" % (v, " ".join("%.1f-%.1f" % s for s in spans)))

    walls = [0.0] + verts + [425.0]
    print("\nopenings no vertical passes through, and the column they sit in:")
    print("%-18s %-16s %6s %-18s %s"
          % ("u span", "v span", "band", "column", "row there?"))
    orphans = []
    for o in sorted(boxes, key=lambda q: q["u0"]):
        inside = [u for u in verts if o["u0"] + EPS < u < o["u1"] - EPS]
        if inside:
            continue
        lo = max(w for w in walls if w <= o["u0"] + EPS)
        hi = min(w for w in walls if w >= o["u1"] - EPS)
        band = "upper" if 0.5 * (o["v0"] + o["v1"]) > 35 else "lower"
        orphans.append((o, lo, hi, band))
        spans = []
        for v, sp in ref_rows(want):
            for a, b in sp:
                if a >= lo - 0.2 and b <= hi + 0.2 and abs(v - 0.5 * (o["v0"] + o["v1"])) < 25:
                    spans.append("%.1f over %.1f-%.1f" % (v, a, b))
        print("%7.1f-%7.1f %6.1f-%6.1f %6s %7.1f-%7.1f  %s"
              % (o["u0"], o["u1"], o["v0"], o["v1"], band, lo, hi,
                 "; ".join(spans) or "-"))

    print("\n%d openings carry no vertical" % len(orphans))
    upper = [x for x in orphans if x[3] == "upper"]
    lower = [x for x in orphans if x[3] == "lower"]
    print("  upper band: %d, lower band: %d" % (len(upper), len(lower)))
    for band, group in (("upper", upper), ("lower", lower)):
        cols = sorted({(round(lo, 1), round(hi, 1)) for _, lo, hi, _ in group})
        print("  %s band columns: %s" % (band, cols or "none"))


if __name__ == "__main__":
    main()

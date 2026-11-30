"""After the first cut on plate G, where does the model's x70 come from?

MoI cuts u30 then u100.  The model cuts x30 then x70 -- an edge that is not a
hole centre at all.  Print every usable candidate of the right-hand piece, with
the ring it came from and the edge length, so x70 can be identified before any
rule is changed.
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs  # noqa: E402

import arc_recursion as ar  # noqa: E402
import primal_recursion as pr  # noqa: E402
import synth_probe  # noqa: E402
from synth_order import CASES  # noqa: E402

OUT_STP = "D:/moi_capture/_oracle/seek_g.stp"


def rows_of(region):
    out = []
    for ri, ring in enumerate(region):
        pts = ring["pts"]
        for i, j, e, span, cuttable in ar.runs(ring):
            if not cuttable or not e.get("line"):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            trial = pr.split_region(region, e["mid"], d)
            if not (trial and len(trial) == 2 and all(trial)):
                continue
            axis = "V" if abs(d[0]) < 1e-6 else ("H" if abs(d[1]) < 1e-6 else "?")
            pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
            out.append((ri, i, axis, pos, span, len(pts),
                        float(pts[:, 0].min()), float(pts[:, 0].max()),
                        float(pts[:, 1].min()), float(pts[:, 1].max())))
    return out


def main():
    key = sys.argv[1] if len(sys.argv) > 1 else "G"
    pw, pd, holes = CASES[key]
    writer = STEPControl_Writer()
    writer.Transfer(synth_probe.plate(holes, pw, pd), STEPControl_AsIs)
    writer.Write(OUT_STP)
    region = ar.load(0, path=OUT_STP, pick="most_loops")
    print("case %s: %d rings" % (key, len(region)))
    rows = rows_of(region)
    print("all usable candidates on the whole plate: %d" % len(rows))
    for r in rows[:8]:
        print("  ring %d run %d  %s %7.2f  len %6.2f  ring bbox u %.1f..%.1f v %.1f..%.1f"
              % (r[0], r[1], r[2], r[3], r[4], r[6], r[7], r[8], r[9]))
    first = rows[0]
    d = np.array([1.0, 0.0]) if first[2] == "H" else np.array([0.0, 1.0])
    m = np.array([first[3], 0.0]) if first[2] == "V" else np.array([0.0, first[3]])
    left, right = pr.split_region(region, m, d)
    print("\nfirst cut %s %.2f -> %d + %d rings" % (first[2], first[3], len(left), len(right)))
    for name, piece in (("left", left), ("right", right)):
        print("\n-- %s piece: %d rings" % (name, len(piece)))
        for k, ring in enumerate(piece):
            pts = ring["pts"]
            print("   ring %d  %2d pts  u %6.2f..%6.2f  v %6.2f..%6.2f"
                  % (k, len(pts), pts[:, 0].min(), pts[:, 0].max(),
                     pts[:, 1].min(), pts[:, 1].max()))
        for r in rows_of(piece):
            print("   CUT ring %d run %d  %s %7.2f  len %6.2f" % (r[0], r[1], r[2], r[3], r[4]))


if __name__ == "__main__":
    main()

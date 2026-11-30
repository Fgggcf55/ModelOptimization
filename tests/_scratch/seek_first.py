"""Every usable first cut on face 288, sorted by u and by length.

If "rightmost  wins" were the rule, V390.5 would be the first cut and the answer
would be obvious.  If it is not even close on the u axis, then the reference's
first cut is "first in the array", and the ring order is the thing to chase.

    python tests/_scratch/seek_first.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

import arc_recursion as ar  # noqa: E402
import replay  # noqa: E402


def main():
    region = ar.load(288)
    rows = []
    for ri, ring in enumerate(region):
        for i, j, e, span, cuttable in ar.runs(ring):
            if not cuttable or not e.get("line"):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            trial = ar.split_region(region, e["mid"], d)
            if not (trial and len(trial) == 2 and all(trial)):
                continue
            axis = "V" if abs(d[0]) < 1e-6 else ("H" if abs(d[1]) < 1e-6 else "?")
            pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
            # the strip the cut would leave on its narrow side
            pts = ring["pts"]
            if axis == "V":
                narrow = min(pos - float(pts[:, 0].min()), float(pts[:, 0].max()) - pos)
            else:
                narrow = min(pos - float(pts[:, 1].min()), float(pts[:, 1].max()) - pos)
            rows.append((ri, axis, round(pos, 2), round(span, 2), round(narrow, 2)))
    print("usable first cuts on the whole face: %d" % len(rows))
    print("\nby u descending (rightmost first):")
    for r in sorted(rows, key=lambda q: -q[2])[:8]:
        tag = "  <== reference first cut" if replay.is_ref(r[1], r[2]) else ""
        print("   ring %2d  %s %8.2f  len %6.2f  narrow strip %6.2f%s"
              % (r[0], r[1], r[2], r[3], r[4], tag))
    print("\nby narrow strip ascending (thinnest first):")
    for r in sorted(rows, key=lambda q: q[4])[:8]:
        tag = "  <== reference first cut" if replay.is_ref(r[1], r[2]) else ""
        print("   ring %2d  %s %8.2f  len %6.2f  narrow strip %6.2f%s"
              % (r[0], r[1], r[2], r[3], r[4], tag))
    print("\nby length ascending (shortest cut first):")
    for r in sorted(rows, key=lambda q: q[3])[:8]:
        tag = "  <== reference first cut" if replay.is_ref(r[1], r[2]) else ""
        print("   ring %2d  %s %8.2f  len %6.2f  narrow strip %6.2f%s"
              % (r[0], r[1], r[2], r[3], r[4], tag))
    print("\nin ring order as loaded (the array order):")
    for r in rows[:6]:
        tag = "  <== reference first cut" if replay.is_ref(r[1], r[2]) else ""
        print("   ring %2d  %s %8.2f  len %6.2f  narrow strip %6.2f%s"
              % (r[0], r[1], r[2], r[3], r[4], tag))


if __name__ == "__main__":
    main()

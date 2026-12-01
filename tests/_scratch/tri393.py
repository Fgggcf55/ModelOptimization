"""The last cell on face 42: what four edges bound u 226-230.5, v 52.9-56.3.

    python tests/_scratch/tri393.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np                                              # noqa: E402
import cross_row as CR                                          # noqa: E402
import orders42 as O42                                          # noqa: E402
import other_faces as O                                         # noqa: E402
import weld42 as W                                              # noqa: E402
from forgebridge import paving                                  # noqa: E402


def build():
    region, cells, cols, rows_ = CR.reference(42)
    seq = O42.seq_window(lo105=O42.ROW)
    seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
    at = max(k for k, t in enumerate(seq)
             if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
    seq.insert(at + 1, (185.75, "V", O42.ROW2, None, None))
    regions = [region]
    log = []
    for position, axis, vlo, vhi, ub in seq:
        band = (vlo, vhi) if (vlo is not None or vhi is not None) else None
        before = len(regions)
        n = W.apply_uv(regions, position, axis, band, ub, True)
        log.append((axis, position, n, before, len(regions)))
    return region, cells, regions, log


def sliver(regions):
    """The piece that is only in the defect window, if it exists."""
    out = []
    for piece in regions:
        ring = max(piece, key=lambda r: abs(paving._area(r["pts"])))["pts"]
        u0, u1 = float(ring[:, 0].min()), float(ring[:, 0].max())
        v0, v1 = float(ring[:, 1].min()), float(ring[:, 1].max())
        if 225.0 < u0 < 231.0 and 52.0 < v0 < 54.0 and u1 < 232.0 and v1 < 57.0:
            out.append((round(u0, 2), round(u1, 2), round(v0, 2), round(v1, 2),
                        round(abs(paving._area(ring)), 2)))
    return out


def main():
    region, cells, regions, log = build()
    print("cells %d" % len(regions))
    print("--- when does the sliver appear ---")
    seq = O42.seq_window(lo105=O42.ROW)
    seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
    at = max(k for k, t in enumerate(seq)
             if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
    seq.insert(at + 1, (185.75, "V", O42.ROW2, None, None))
    live = [region]
    print("  start        %s" % (sliver(live) or "-"))
    for position, axis, vlo, vhi, ub in seq:
        band = (vlo, vhi) if (vlo is not None or vhi is not None) else None
        W.apply_uv(live, position, axis, band, ub, True)
        got = sliver(live)
        print("  %s %7.2f  %s" % (axis, position, got or "-"))
    print("--- own cells touching u > 220 ---")
    for piece in regions:
        ring = max(piece, key=lambda r: abs(paving._area(r["pts"])))["pts"]
        u0, u1 = float(ring[:, 0].min()), float(ring[:, 0].max())
        v0, v1 = float(ring[:, 1].min()), float(ring[:, 1].max())
        if u1 < 219:
            continue
        print("  u %8.2f-%-8.2f v %7.2f-%-7.2f  n %3d  area %8.2f"
              % (u0, u1, v0, v1, len(ring), abs(paving._area(ring))))
    print("--- reference cells touching u > 220 ---")
    for q in cells:
        u0, u1 = float(q[:, 0].min()), float(q[:, 0].max())
        if u1 < 219:
            continue
        print("  u %8.2f-%-8.2f v %7.2f-%-7.2f  n %3d  area %8.2f"
              % (u0, u1, float(q[:, 1].min()), float(q[:, 1].max()),
                 len(q), abs(paving._area(q))))
    print("--- the 226 vertical: where the reference has material on it ---")
    for q in cells:
        for i in range(len(q)):
            a, b = q[i], q[(i + 1) % len(q)]
            if abs(a[0] - 226.0) < 0.05 and abs(b[0] - 226.0) < 0.05:
                print("  ref edge u=226  v %.2f-%.2f"
                      % (min(a[1], b[1]), max(a[1], b[1])))
    print("--- openings that straddle u=226 ---")
    for o in paving.openings(region):
        if o["u0"] < 226.0 < o["u1"]:
            print("  u %.2f-%.2f v %.2f-%.2f" % (o["u0"], o["u1"], o["v0"], o["v1"]))
    print("--- openings that straddle v=52.9 / 56.3 / 51.6 near u 226-232 ---")
    for o in paving.openings(region):
        if o["u1"] < 220:
            continue
        print("  u %7.2f-%-7.2f v %6.2f-%-6.2f" % (o["u0"], o["u1"], o["v0"], o["v1"]))
    print("--- order log (axis, position, cuts, before, after) ---")
    for row in log:
        print("  %s %7.2f  cut %d  %d -> %d" % row)


if __name__ == "__main__":
    main()

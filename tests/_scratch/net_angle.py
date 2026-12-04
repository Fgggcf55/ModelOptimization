"""Reproduce my_compute_net_constants on face 23/26: control-net angle sums per column.

The function walks the rational control net (point / weight), and for each row sums
the turning angles between consecutive control-polygon segments, keeping the maximum,
then converts radians to degrees.  ComputeNetConstants is called with only the two
angle outputs, and TestAgainstTolerances compares both against cache+0x438 (12 deg
on a curved surface) to decide whether a node may build a block grid.

Here we approximate that number with Greville abscissae, per base column, to see
whether the first two columns really are the only ones above 12 deg.
"""
import sys

import numpy as np

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool


def greville(knots, degree, n_poles):
    out = []
    for i in range(n_poles):
        seg = knots[i + 1:i + degree + 1]
        out.append(float(sum(seg)) / len(seg))
    return np.asarray(out)


def net_angle(pts, deg=True):
    """Sum of turning angles along a polyline, in degrees."""
    total = 0.0
    for i in range(len(pts) - 2):
        a = pts[i + 1] - pts[i]
        b = pts[i + 2] - pts[i + 1]
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        if na < 1e-9 or nb < 1e-9:
            continue
        c = float(np.clip(a @ b / (na * nb), -1.0, 1.0))
        total += float(np.arccos(c))
    return np.degrees(total) if deg else total


def load(face_index):
    doc, label = cad_source.read_definition(
        Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad") / "9.xbf")
    sh = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, _ = C._faces(sh, tolerant=True)
    surf = faces[face_index - 1][0]
    g = surf.Surface()
    if hasattr(g, "Surface"):
        g = g.Surface()
    if not hasattr(g, "NbUPoles"):
        return None
    pu, pv = g.NbUPoles(), g.NbVPoles()
    poles = [[np.array(g.Pole(i + 1, j + 1).Coord()) for j in range(pv)] for i in range(pu)]
    weights = [[float(g.Weight(i + 1, j + 1)) for j in range(pv)] for i in range(pu)]
    pts = np.array([[p / w for p, w in zip(rp, rw)] for rp, rw in zip(poles, weights)])
    def expand(kn, mu):
        out = []
        for k, m in zip(kn, mu):
            out.extend([float(k)] * int(m))
        return out
    uk = expand(list(g.UKnots()), list(g.UMultiplicities()))
    vk = expand(list(g.VKnots()), list(g.VMultiplicities()))
    return g, pts, (uk, vk), (g.UDegree(), g.VDegree())


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "detail":
        detail(int(sys.argv[2]) if len(sys.argv) > 2 else 23)
        sys.exit(0)
    face = int(sys.argv[1]) if len(sys.argv) > 1 else 23
    cols = [float(x) for x in sys.argv[2:]] or None
    got = load(face)
    if got is None:
        print("face %d is not a BSpline" % face)
        return
    g, pts, (uk, vk), (du, dv) = got
    n_u, n_v = pts.shape[0], pts.shape[1]
    gu = greville(uk, du, n_u)
    gv = greville(vk, dv, n_v)
    if cols is None:
        n = 11
        cols = list(np.linspace(0.0, 1.0, n + 1))
    print("face %d  poles %dx%d  degree %d,%d" % (face, n_u, n_v, du, dv))
    print("  u greville: %s" % " ".join("%.4f" % x for x in gu[:6]) + " ...")
    print("  v greville: %s" % " ".join("%.4f" % x for x in gv))
    print()
    print(" col        u range          poles  net angle (deg)   chord (mm)")
    for i in range(len(cols) - 1):
        a, b = cols[i], cols[i + 1]
        idx = [j for j, x in enumerate(gu) if a - 1e-9 <= x <= b + 1e-9]
        if len(idx) < 3:
            lo = max(0, min(range(n_u), key=lambda j: abs(gu[j] - a)) - 1)
            hi = max(0, min(range(n_u), key=lambda j: abs(gu[j] - b)) + 1)
            idx = list(range(lo, hi + 1))
        idx = [min(j, n_u - 1) for j in idx]
        best = 0.0
        best_row = 0
        for r in range(n_v):
            ang = net_angle(pts[idx, r, :])
            if ang > best:
                best, best_row = ang, r
        chord = float(np.linalg.norm(pts[idx[-1], best_row] - pts[idx[0], best_row]))
        print("  %2d  %.4f-%.4f   %4d   %10.2f          %8.1f%s"
              % (i + 1, a, b, len(idx), best, chord, "" if best <= 12.0 else "   > 12"))


def detail(face):
    """Full-face net angle and, inside column 1, where the turning sits."""
    got = load(face)
    g, pts, (uk, vk), (du, dv) = got
    n_u, n_v = pts.shape[0], pts.shape[1]
    gu = greville(uk, du, n_u)
    print("full face net angle: %.2f deg (row max)" % max(net_angle(pts[:, r, :]) for r in range(n_v)))
    for half in ((0.0, 0.5), (0.5, 1.0)):
        idx = [j for j, x in enumerate(gu) if half[0] - 1e-9 <= x <= half[1] + 1e-9]
        print("  half %.1f-%.1f: %.2f deg" % (half[0], half[1],
              max(net_angle(pts[idx, r, :]) for r in range(n_v))))
    print()
    print("turning per consecutive control-polygon segment, u < 0.12 (row 0):")
    for j in range(0, 16):
        a = pts[j + 1, 0] - pts[j, 0]
        b = pts[j + 2, 0] - pts[j + 1, 0]
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        c = float(np.clip(a @ b / (na * nb), -1.0, 1.0)) if na > 1e-9 and nb > 1e-9 else 1.0
        print("   pole %2d  u %.5f  seg %6.2f mm  turn %6.2f deg"
              % (j, gu[j], na, np.degrees(np.arccos(c))))


if __name__ == "__main__":
    main()

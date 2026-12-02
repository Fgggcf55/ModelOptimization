"""What would a locally-refined grid buy, before any of it goes into the product?

    python tests/_scratch/local_law.py [def] [face ...] [--k 15] [--cap 3.0]

§98.6 measured the direction (a curvature-graded density gives face 23 a max of
31.5 instead of 39.5) and the wrong landing place (`_parameters`, which is called
once for the axis iso and once for the CAD edge, so the two sampled different
points -- 57 mm apart at the folded end).

This probe keeps the product code untouched.  It reads the settled cell counts,
builds a density along one axis of one face,

    rho(s) = sqrt(kappa(s) + kappa_peak / k)          k = 15 by the --k flag

partitions that axis uniformly *in rho* so the flat end keeps exactly the cell
length the uniform grid has (L / n) and the tight end gets cells L / (n * 4) --
which is MoI's own split on face 23 (0.023 / 0.090 = 1/3.9), then temporarily
patches `_parameters` with that partition and lets the real `_grid_mesh` build
the face.  The deviation is measured the way `deviation.py` does: centroid plus
three edge midpoints per triangle, each to the face it belongs to.

If the measured p50/max here do not reach the MoI numbers, the product change is
not worth making.
"""
import os
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

args = [a for a in sys.argv[1:] if not a.startswith("--")]
KW = {}
for i, a in enumerate(sys.argv[1:]):
    if a.startswith("--"):
        KW[a[2:]] = float(sys.argv[i + 2])
IDENT = int(args[0]) if args else 9
WANT = [int(x) for x in args[1:]] or [23, 27, 26, 28]
SHAPE_K = KW.get("k", 15.0)
CAP = KW.get("cap", 3.0)


def gap(points, surface):
    out = np.empty(len(points))
    for i, p in enumerate(points):
        projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), surface)
        out[i] = projection.LowerDistance() if projection.NbPoints() else np.inf
    return out


def params_at(curve, a, b, frac):
    """Parameters on ``curve`` at the given normalised arc-length fractions."""
    length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
    out = []
    for f in frac:
        if f <= 0.0:
            out.append(a)
            continue
        if f >= 1.0:
            out.append(b)
            continue
        step = GCPnts_AbscissaPoint(curve, f * length, a, 1e-9)
        out.append(step.Parameter() if step.IsDone() else a + (b - a) * f)
    return np.array(out)


def profile(surf, bounds, axis, count=400):
    """Arc length and curvature along the face's mid iso row (wide-chord kappa)."""
    curve, a, b = C._iso(surf, bounds, axis, 0.5)
    ts = np.linspace(a, b, count + 1) if curve.GetType() != 0 else np.linspace(a, b, count + 1)
    pts = np.array([curve.Value(float(t)).Coord() for t in ts])
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    total = s[-1]
    # Wide chord: the turn across five samples divided by the arc it spans, so a
    # BSpline knot does not read as curvature.
    half = 2
    kappa = np.zeros(len(ts))
    for i in range(len(ts)):
        lo, hi = max(i - half, 0), min(i + half + 1, len(ts) - 1)
        v1, v2 = pts[i] - pts[lo], pts[hi] - pts[i]
        n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
        if n1 < 1e-9 or n2 < 1e-9:
            kappa[i] = kappa[i - 1] if i else 0.0
            continue
        cosine = np.clip(v1 @ v2 / (n1 * n2), -1.0, 1.0)
        span = s[hi] - s[lo]
        kappa[i] = np.arccos(cosine) / max(span, 1e-9)
    kappa = np.maximum(kappa, 0.0)
    # Smooth over the same wide chord so the density has no single-sample spike.
    pad = np.pad(kappa, 6, mode="edge")
    kappa = np.convolve(pad, np.ones(13) / 13.0, mode="valid")
    return s / max(total, 1e-12), kappa, total


def graded(n, s, kappa, k=15.0):
    """Partition of [0,1] that keeps L/n in the flat end and refines the bend."""
    peak = float(kappa.max())
    if peak <= 0.0:
        return np.linspace(0.0, 1.0, n + 1), n
    rho = np.sqrt(kappa + peak / k)
    # cumulative density, trapezoid on the (non-uniform) s samples
    cum = np.concatenate([[0.0], np.cumsum(0.5 * (rho[1:] + rho[:-1]) * np.diff(s))])
    total = cum[-1]
    floor = float(rho.min())
    # Cell length in the flat end is total_c / (rho_min * N); pin it to L / n.
    n_new = int(np.ceil(total * n / (floor * max(s[-1], 1e-12))))
    n_new = min(n_new, int(n * CAP))
    targets = np.linspace(0.0, total, n_new + 1)
    frac = np.interp(targets, cum, s)
    frac[0], frac[-1] = 0.0, 1.0
    return frac, n_new


class Patched:
    """Route `_parameters` through a fraction table for one cell count."""

    def __init__(self, n, frac, sides=None, axis=None):
        self.n, self.frac = n, frac
        self.sides, self.axis = sides, axis
        self.saved = sides[axis]["cells"] if sides is not None else None
        self.old = C._parameters
        self.hits = 0

    def __enter__(self):
        def patched(curve, n, a, b):
            if n != self.n:
                return self.old(curve, n, a, b)
            self.hits += 1
            return params_at(curve, a, b, self.frac)

        if self.sides is not None:
            self.sides[self.axis]["cells"] = len(self.frac) - 1
        C._parameters = patched
        return self

    def __exit__(self, *exc):
        C._parameters = self.old
        if self.sides is not None:
            self.sides[self.axis]["cells"] = self.saved


def graded_samples(edges, base, entry, frac):
    """The same CAD points `_edge_samples` would give, at the graded fractions."""
    out = {}
    for key, inverted in entry["segs"]:
        edge = edges.FindKey(key)
        curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
        # A side whose edge runs against the face's own direction takes the table
        # backwards, or the tight cells land at the wrong end.
        f = 1.0 - frac[::-1] if inverted else frac
        ts = params_at(curve, curve.FirstParameter(), curve.LastParameter(), f)
        out[key] = C._edge_samples(edge, len(frac) - 1, list(ts[1:-1]))
    return out


def side_error(surf, bounds, reverse, side, k, shared):
    """What `_grid_mesh`'s shared-edge guard would measure for one side."""
    curve, a0, a1 = C._iso(surf, bounds, 1 if k < 2 else 0, k % 2)
    moving = C._parameters(curve, len(shared) - 1, a0, a1)
    fixed = np.full_like(moving, bounds[k])
    points, _ = C._surface_points(
        surf, fixed if k < 2 else moving, moving if k < 2 else fixed, reverse
    )
    return float(np.linalg.norm(np.asarray(points) - shared, axis=1).max())


def rebuild(surf, bounds, rev, sides, edges, base, entry, frac, axis, n_old):
    """Mesh the face with both sides of `axis` graded, interior on the same table."""
    inner = dict(sides)
    pair = (2, 3) if axis == 0 else (0, 1)
    if not all(sides[k]["segs"] for k in pair):
        raise ValueError("side has no CAD edge of its own")
    samples = dict(base)
    for k in pair:
        inner[k] = dict(sides[k], cells=len(frac) - 1)
        samples.update(graded_samples(edges, base, sides[k], frac))
    with Patched(len(frac) - 1, frac) as patched:
        for k in pair:
            shared = C._side_points(inner[k], samples)
            print("             side %d: %d points, worst gap %.3e mm"
                  % (k, len(shared), side_error(surf, bounds, rev, inner[k], k, shared)))
        pos, tri, _ = C._grid_mesh(surf, bounds, rev, inner, samples)
    return pos, tri, patched.hits


def report(tag, pos, tri, surface):
    pos = np.asarray(pos, dtype=float)
    A = pos[tri]
    probes = np.concatenate(
        [A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1
    )
    d = gap(probes.reshape(-1, 3), surface).reshape(len(tri), 4)
    per = d.max(1)
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    at = np.percentile(per, [50, 90, 99, 100])
    print("  %-10s %5d tris  %7.3f m2  p50 %6.2f p90 %6.2f p99 %6.2f max %6.2f"
          % (tag, len(tri), area.sum() / 1e6, *at))


def sweep(faces):
    """Dry run: what would every grid face ask for, and what does it cost?"""
    rows = []
    before = after = 0
    for fi, (surf, bounds, rev, loops, sides) in enumerate(faces, 1):
        if not sides:
            continue
        nu, nv = sides[2]["cells"], sides[0]["cells"]
        before += 2 * nu * nv
        new = [nu, nv]
        detail = []
        for axis, n in ((0, nu), (1, nv)):
            if n < 2:
                continue
            s, kappa, total = profile(surf, bounds, axis)
            if kappa.max() <= 0.0:
                continue
            frac, n_new = graded(n, s, kappa, SHAPE_K)
            if n_new > n:
                new[axis] = n_new
                detail.append("%s %d->%d" % ("uv"[axis], n, n_new))
        after += 2 * new[0] * new[1]
        if detail:
            rows.append((fi, nu, nv, new[0], new[1], ", ".join(detail)))
    for row in rows:
        print("  face %2d  %2dx%-2d -> %2dx%-2d  %s" % row)
    print("grid triangles %d -> %d (x%.2f), %d of %d faces graded"
          % (before, after, after / max(before, 1), len(rows),
             sum(1 for *_, s in faces if s)))
    return before, after


def main():
    doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
    if os.environ.get("FB_SWEEP"):
        sweep(faces)
        return
    base = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

    for fi in WANT:
        surf, bounds, rev, loops, sides = faces[fi - 1]
        if not sides:
            print("face %d: not a grid face" % fi)
            continue
        surface = surf.Surface().Surface()
        print("\nface %d: v %d x u %d cells" % (fi, sides[0]["cells"], sides[2]["cells"]))
        pos, tri, _ = C._grid_mesh(surf, bounds, rev, sides, base)
        report("uniform", pos, tri, surface)

        for axis, name in ((0, "u"), (1, "v")):
            n = sides[2]["cells"] if axis == 0 else sides[0]["cells"]
            if n < 2:
                continue
            s, kappa, total = profile(surf, bounds, axis)
            frac, n_new = graded(n, s, kappa, SHAPE_K)
            print("  axis %s: n %d -> %d (x%.2f)  kappa peak %.3e  cells mm %s"
                  % (name, n, n_new, n_new / n, kappa.max(),
                     np.round(np.diff(frac) * total).astype(int)[:8]))
            try:
                p2, t2, hits = rebuild(
                    surf, bounds, rev, sides, edges, base,
                    sides[2 if axis == 0 else 0], frac, axis, n,
                )
            except Exception as exc:                          # noqa: BLE001
                print("  %-10s %s: %s" % ("graded", name, exc))
                continue
            print("             _parameters hits %d" % hits)
            report("graded " + name, p2, t2, surface)


if __name__ == "__main__":
    main()

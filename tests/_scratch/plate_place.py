"""One face, one column count, three placements: which one is MoI's?

Three numbers already disagree about face 23 at 15 columns.  Round 41's seam
union measured 26.509 mm, plate_grade.py's sag-graded set measures 15.148, and
equal arc measures 22.573.  A factor of 1.8 between two placements of the same
15 columns is not noise, so this probe holds the count fixed and varies only
where the columns go:

  arc     _parameters -- equal arc along the mid-line, what the settle writes
  net     _net_split from the base grid -- bisect the cells that turn past 12
          degrees, which is the rule section 142 read out of NMTLib and which
          produced MoI's own 15 in round 40 with no fitted number
  grade   sag-equalised inside a width band (edge_grade.py's fixed point)

Each is measured on the mesh that will be exported: the face's own max (gate 6)
and the chord sag on its own boundary rows (gate 7).  No seam union is involved,
so a boundary artefact cannot be mistaken for a placement result.

    python tests/_scratch/plate_place.py [def] [angle] [face] [n ...]
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
WANT = [int(x) for x in sys.argv[3:4]] or [23]
COUNTS = [int(x) for x in sys.argv[4:]] or [13, 15, 16, 21]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)


def sag(curve, t0, t1, n=9):
    p0 = np.array(curve.Value(float(t0)).Coord())
    p1 = np.array(curve.Value(float(t1)).Coord())
    d = p1 - p0
    length = float(np.linalg.norm(d))
    if length < 1e-9:
        return 0.0
    ts = np.linspace(t0, t1, n)[1:-1]
    pts = np.array([list(curve.Value(float(t)).Coord()) for t in ts])
    rel = pts - p0
    along = np.clip(rel @ d / (length * length), 0.0, 1.0)
    return float(np.linalg.norm(rel - along[:, None] * d, axis=1).max())


def grade(curves, n, a, b, ratio, rounds=10):
    ts = np.array(C._parameters(curves[0], n, a, b), float)
    for _ in range(rounds):
        h = np.diff(ts)
        k = np.zeros(len(h))
        for c in curves:
            k = np.maximum(k, np.array(
                [sag(c, t0, t1) / max(dd * dd, 1e-12)
                 for t0, t1, dd in zip(ts[:-1], ts[1:], h)]))
        want = 1.0 / np.sqrt(np.maximum(k, k.max() * 1e-3))
        want = want / want.mean()
        want = np.clip(want, 1.0 / ratio, float(ratio))
        want = want / want.sum()
        arcs = np.array([0.0] + [float(GCPnts_AbscissaPoint.Length_s(curves[0], a, t))
                                 for t in ts[1:]])
        target = np.concatenate([[0.0], np.cumsum(want) * arcs[-1]])
        ts = np.interp(target, arcs, ts)
    ts[0], ts[-1] = a, b
    return ts


def net_split(surf, bounds, axis, base_n, angle, depth=2):
    curve, a, b = C._iso(surf, bounds, axis, 0.5)
    base = C._parameters(curve, base_n, a, b)
    got = C._control_net(surf)
    if got is None:
        return None
    net = got
    geometry = surf.Surface().Surface()
    lo, hi = bounds[2], bounds[3]
    clipped = True

    def turn(x0, x1):
        if clipped:
            r = C._clipped_net_angle(geometry, x0, x1, lo, hi)
            if r is not None:
                return r
        return C._column_net_angle(net[0], net[1], x0, x1, range(net[0].shape[1]))

    return np.asarray(C._net_split(base, net[0], net[1], angle, depth, turn), float)


def gap(surf, pts):
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        if isinstance(surf, BRepAdaptor_Surface):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            out[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
        else:
            out[i] = abs(surf.Distance(gp_Pnt(*p)))
    return out


def probes(A):
    return np.concatenate([A.mean(1, keepdims=True),
                           (A + np.roll(A, -1, axis=1)) * 0.5], axis=1)


print("%4s %4s %6s %5s %7s %8s %s"
      % ("face", "n", "place", "tris", "max", "outline", "gaps mm"))
for fi, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides or (fi + 1) not in WANT:
        continue
    face = fi + 1
    midline, a, b = C._iso(surf, bounds, 0, 0.5)
    rows = [C._iso(surf, bounds, 0, 0.0)[0], C._iso(surf, bounds, 0, 1.0)[0]]
    base_n = 11 if face in (23, 27) else 10
    keys = [sides[2]["segs"][0][0], sides[3]["segs"][0][0]]
    for nu in COUNTS:
        for name in ("arc", "net", "grade"):
            if name == "arc":
                breaks = np.array(C._parameters(midline, nu, a, b), float)
            elif name == "net":
                breaks = net_split(surf, bounds, 0, base_n, ANGLE)
                if breaks is None:
                    continue
            else:
                breaks = grade(rows, nu, a, b, 2.0)
            s = {k: dict(v) for k, v in sides.items()}
            samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k))
                       for k, n in counts.items()}
            for side in (2, 3):
                entry = s[side]
                entry["cells"] = len(breaks) - 1
                if entry["pole"] or len(entry["segs"]) != 1:
                    continue
                params = breaks[::-1] if entry["segs"][0][1] else breaks
                ts = C._follow_params(surf, bounds, 0, side, params,
                                      edges.FindKey(entry["segs"][0][0]))
                if ts is None:
                    print("%4d %4d %6s   follow failed" % (face, nu, name))
                    continue
                entry["breaks"] = params
                samples[entry["segs"][0][0]] = C._edge_samples(
                    edges.FindKey(entry["segs"][0][0]), 0, ts)
            try:
                p, t, _ = C._grid_mesh(surf, bounds, rev, s, samples)
            except Exception as exc:
                print("%4d %4d %6s   %s" % (face, nu, name, exc))
                continue
            p = np.asarray(p, float)
            A = p[np.asarray(t)]
            mx = float(gap(surf, probes(A).reshape(-1, 3)).reshape(len(A), -1).max())
            outline = 0.0
            for side in (2, 3):
                entry = s[side]
                if entry["pole"] or len(entry["segs"]) != 1:
                    continue
                ec = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(entry["segs"][0][0])))
                first, last = ec.FirstParameter(), ec.LastParameter()
                params = np.asarray(entry["breaks"], float)
                if entry["segs"][0][1]:
                    params = params[::-1]
                ts = C._follow_params(surf, bounds, 0, side, params,
                                      edges.FindKey(entry["segs"][0][0]))
                if ts is None:
                    continue
                outline = max(outline, C._polyline_sag(ec, [first, *ts, last]))
            gaps = np.diff([float(GCPnts_AbscissaPoint.Length_s(midline, a, t))
                            for t in breaks])
            print("%4d %4d %6s %5d %7.3f %8.2f  %s"
                  % (face, nu, name, 2 * len(breaks[1:-1]) + 2, mx, outline,
                     "/".join("%.0f" % g for g in gaps)))

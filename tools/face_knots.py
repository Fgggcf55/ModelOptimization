"""Are the polygon boundaries the surface's own knot lines?

    ./runtime/python.exe tools/face_knots.py [def] [--obj path] [--faces 15,31]

Round 4 found face 15/31's u values are exactly k/7 and face 23/27's are the
midpoints 0.093353 -> 0.023338/0.046676/0.070015 that section 134 recorded.  A
midpoint k-d tree cannot produce k/7 by itself -- but SubdivideNode snaps every
split to a knot (IwSurfaceCache.cpp, SnapToKnots(span/1e4)), so if the surface's
own knot vector sits at those parameters then repeated midpoint-bisection-plus-snap
explains both observations with no separate base-count writer.

This reads the knot vectors of the cached faces and compares them, normalised to
each face's trimmed domain, against the UV values the MoI OBJ actually uses.  If
the two sets coincide the hypothesis holds and the algorithm to port is:

    base columns = knot lines of the surface, clipped to the trimmed domain
    in-cell      = midpoint bisection, snapped to knots
"""
import argparse
import collections
import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests")

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_BSplineSurface, GeomAbs_BezierSurface
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

STORE = "tests/runs/hull4/out/USSnathonjames01assem.glb.cad"


def array_of(handle):
    """OCP hands back a TColStd_HArray1OfReal; unwrap it, then index the array."""
    if hasattr(handle, "Array1"):
        handle = handle.Array1()
    lo, hi = handle.Lower(), handle.Upper()
    out = []
    for i in range(lo, hi + 1):
        for name in ("Value", "GetValue", "at"):
            method = getattr(handle, name, None)
            if method is not None:
                out.append(float(method(i)))
                break
        else:
            out.append(float(handle[i]))
    return out


def knots_of(bs, which):
    """Distinct knots of one direction, via the Geom_BSplineSurface accessors.

    The TColStd_HArray1OfReal that UKnots() returns has no reader in this binding
    (only SetValue), so the per-index accessors are the way in.
    """
    nb = int(bs.NbUKnots() if which == "u" else bs.NbVKnots())
    knot = bs.UKnot if which == "u" else bs.VKnot
    mult = bs.UMultiplicity if which == "u" else bs.VMultiplicity
    return sorted({float(knot(i)) for i in range(1, nb + 1) if int(mult(i)) > 0})


def obj_uv(path, owner_path):
    """Per CAD face, the sorted u and v values the OBJ uses."""
    owner = json.loads(open(owner_path, encoding="utf-8").read())["owner"]
    uvs, faces = [], []
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("vt "):
            parts = line.split()
            uvs.append((float(parts[1]), float(parts[2])))
        elif line.startswith("f "):
            faces.append(line.split()[1:])
    buckets = collections.defaultdict(set)
    for i, face in enumerate(faces):
        if i >= len(owner) or int(owner[i]) < 0:
            continue
        for token in face:
            parts = token.split("/")
            if len(parts) > 1 and parts[1]:
                buckets[int(owner[i])].add(int(parts[1]) - 1)
    return {face: (sorted({round(uvs[i][0], 7) for i in idx}),
                   sorted({round(uvs[i][1], 7) for i in idx}))
            for face, idx in buckets.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("definition", nargs="?", type=int, default=9)
    ap.add_argument("--obj", default="tests/_scratch/_out/hull4_uc.obj")
    ap.add_argument("--owner", default="tests/_scratch/_out/moi_owner.json")
    ap.add_argument("--faces", default="15,23,31")
    ns = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    import pathlib
    doc, label = cad_source.read_definition(pathlib.Path(STORE) / ("%d.xbf" % ns.definition))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, _edges = C._faces(shape, tolerant=True)
    want = {int(x) - 1 for x in ns.faces.split(",") if x.strip()}
    uvs = obj_uv(ns.obj, ns.owner)

    print("def %d: %d faces" % (ns.definition, len(faces)))
    for index, (surf, bounds, _rev, _loops, _sides) in enumerate(faces):
        if index not in want:
            continue
        # Planar faces come back as a bare gp_Pln rather than an adaptor.
        if not hasattr(surf, "GetType"):
            u0, u1, v0, v1 = [float(x) for x in bounds]
            print("\n=== face %d  plan (no knot vector)  u [%.6f, %.6f]" % (index + 1, u0, u1))
            if index in uvs:
                us, vs = uvs[index]
                print("   OBJ u values (%d): %s" % (len(us), us[:14]))
            continue
        kind = int(surf.GetType())
        is_bspline = kind == int(GeomAbs_BSplineSurface)
        is_bezier = kind == int(GeomAbs_BezierSurface)
        u0, u1, v0, v1 = [float(x) for x in bounds]
        print("\n=== face %d  type %d (%s)  u [%.6f, %.6f]  v [%.6f, %.6f]"
              % (index + 1, kind,
                 "BSpline" if is_bspline else ("Bezier" if is_bezier else "other"),
                 u0, u1, v0, v1))
        if not (is_bspline or is_bezier):
            print("   no knot vector on this surface type")
        else:
            bs = surf.BSpline() if is_bspline else surf.Bezier()
            for which, (lo, hi) in (("u", (u0, u1)), ("v", (v0, v1))):
                if hi <= lo:
                    continue
                try:
                    knots = knots_of(bs, which)
                except Exception as exc:  # noqa: BLE001
                    print("   %s knots unreadable: %r" % (which, exc))
                    continue
                norm = sorted({round((k - lo) / (hi - lo), 6) for k in knots if lo - 1e-9 <= k <= hi + 1e-9})
                print("   %s knots (%d distinct inside the trim): %s"
                      % (which, len(norm), norm[:14]))
        if index in uvs:
            us, vs = uvs[index]
            print("   OBJ u values (%d): %s" % (len(us), us[:14]))
            print("   OBJ v values (%d): %s" % (len(vs), vs[:8]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

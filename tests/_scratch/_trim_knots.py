"""Do MoI's columns on the over-paved trim faces sit on the surface's knot lines?

The UV diff (round 140) shows our trim faces 21/29 cram their columns at one end and
span the rest with one triangle, while MoI lays an even column set.  Element 1 of the
MoI model says the base columns are the surface's own knot lines.  This prints, for a
few faces, the knot parameters inside the face's box, the u values our rim samples
already carry, and the u values MoI's polygons actually use -- so the next change can
be judged before any paving code is written.

    python tests/_scratch/_trim_knots.py [def] [faces]
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FACES = [int(x) for x in (sys.argv[2] if len(sys.argv) > 2 else "21,29,26,4").split(",")]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
OBJ = Path("D:/moi_capture/_oracle/hull4_moi.obj")
OWNER = Path("tests/_scratch/_out/moi_owner.json")
MOI_AXES = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])


def load_moi():
    verts, polys = [], []
    for line in OBJ.open(encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            verts.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            polys.append([int(token.split("/")[0]) - 1 for token in line.split()[1:]])
    owner = np.asarray(__import__("json").loads(OWNER.read_text())["owner"])
    return np.asarray(verts, float) @ MOI_AXES.T, polys, owner


def knots(surface, lower, upper):
    """Knot parameters of the underlying BSpline inside one of the face's bounds."""
    from OCP.Geom import Geom_BSplineSurface

    values = []
    try:
        spline = surface.Surface().Surface()
        if isinstance(spline, Geom_BSplineSurface):
            for raw, mult in zip(list(spline.UKnots()), list(spline.UMultiplicities())):
                if lower - 1e-9 <= raw <= upper + 1e-9:
                    values.append(float(raw))
    except Exception as exc:      # noqa: BLE001 - the probe reports, it does not repair
        print("   (knot read failed: %s)" % exc)
    return sorted(set(values))


vertices, polys, owner = load_moi()
_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
classes = {}
faces, edges = C._faces(shape, tolerant=True, classes=classes)

for face in FACES:
    index = face - 1
    surf, bounds, reverse, loops, sides = faces[index]
    (u0, u1), (v0, v1) = np.reshape(bounds, (2, 2))
    u_knots = knots(surf, u0, u1)
    v_knots = knots(surf, v0, v1) if surf.GetType() == BRepAdaptor_Surface.__class__ else []
    their = [p for k, p in enumerate(polys) if owner[k] == index]
    their_used = np.unique(np.concatenate(their))
    u_moi = []
    for point in vertices[their_used]:
        projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*point), surf.Surface().Surface(), u0, u1, v0, v1)
        if projection.NbPoints():
            u_moi.append(projection.LowerDistanceParameters()[0])
    u_moi = np.unique(np.round(u_moi, 6))
    print("face %2d  box u [%.4f, %.4f] v [%.4f, %.4f]" % (face, u0, u1, v0, v1))
    print("   surface %s" % surf.GetType())
    print("   u knots inside box: %s" % (np.round(u_knots, 6).tolist() if u_knots else "none"))
    print("   MoI u values (%d): %s" % (len(u_moi), np.round(u_moi, 5).tolist()[:24]))
    if len(u_moi) > 1:
        steps = np.round(np.diff(u_moi), 5)
        print("   MoI u steps: %s" % steps.tolist()[:20])

    # Is MoI's column set a lattice of the parameter box?  Round 34 found MoI's cells
    # start as a knot span divided into 64 (here 128) equal parts and are then thinned
    # by the angle budget, so the surviving columns sit on that lattice.
    for lattice in (128,):
        steps = np.abs(u_moi * lattice - np.rint(u_moi * lattice))
        near = steps <= 0.10
        print("   lattice 1/%d: %d of %d columns within 0.10 of a step, outliers %s"
              % (lattice, int(near.sum()), len(u_moi),
                 np.round(u_moi[~near], 5).tolist()))

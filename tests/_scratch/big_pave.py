"""Does the CAD paving path actually run on NAUO1, or does it refuse the part?

The CLI run failed with 21,027,238 faces, which is exactly the triangle count --
the signature of a primitive with no recorded CAD runs, i.e. paving never ran.
That is expected from the CLI (retain_ratio 1 with no wiring rule skips
``tessellate``), but the desktop build only enters the window when a part is
switched to n-gons, which is the case the user reported.

So call the paving step directly: read the cached BREP, mesh it the way the app
does, capture the CAD candidates, and ask ``cad_cells.tessellate`` for runs at
ratio 1.0.  It either returns a run list (and the cell count, which is what the
new guard uses) or raises the reason it fell back.

    python tests/_scratch/big_pave.py
"""
import sys
import time

sys.path.insert(0, "app")

import numpy as np  # noqa: E402
from OCP.BRep import BRep_Builder, BRep_Tool  # noqa: E402
from OCP.BRepMesh import BRepMesh_IncrementalMesh  # noqa: E402
from OCP.BRepTools import BRepTools  # noqa: E402
from OCP.TopAbs import TopAbs_FACE  # noqa: E402
from OCP.TopExp import TopExp_Explorer  # noqa: E402
from OCP.TopLoc import TopLoc_Location  # noqa: E402
from OCP.TopoDS import TopoDS, TopoDS_Shape  # noqa: E402

from forgebridge import cad_cells  # noqa: E402
from forgebridge.surface_settings import surface_settings  # noqa: E402

BREP = "D:/moi_capture/_big/nauo1.brep"


def main():
    shape = TopoDS_Shape()
    t0 = time.perf_counter()
    ok = BRepTools.Read_s(shape, BREP, BRep_Builder())
    print("read brep %s in %.0f s" % (bool(ok), time.perf_counter() - t0), flush=True)

    faces = []
    it = TopExp_Explorer(shape, TopAbs_FACE)
    while it.More():
        faces.append(TopoDS.Face_s(it.Current()))
        it.Next()
    print("faces %d" % len(faces), flush=True)

    cache_points = BREP.replace(".brep", "-pos.npy")
    cache_tris = BREP.replace(".brep", "-tri.npy")
    t0 = time.perf_counter()
    BRepMesh_IncrementalMesh(shape, 0.1, False, np.deg2rad(12.0), False)
    print("mesh %.0f s" % (time.perf_counter() - t0), flush=True)

    points, tris = [], []
    base = 0
    for face in faces:
        mesh = BRep_Tool.Triangulation_s(face, TopLoc_Location())
        if mesh is None:
            print("face without triangulation")
            return 1
        for i in range(1, mesh.NbNodes() + 1):
            points.append(mesh.Node(i).Coord())
        for i in range(1, mesh.NbTriangles() + 1):
            a, b, c = mesh.Triangle(i).Get()
            tris.append((base + a - 1, base + b - 1, base + c - 1))
        base += mesh.NbNodes()
    pos = np.asarray(points, dtype=np.float64)
    tri = np.asarray(tris, dtype=np.int64)
    print("source mesh %d triangles / %d vertices" % (len(tri), len(pos)), flush=True)

    t0 = time.perf_counter()
    candidates = {}
    cad_cells.capture(shape, faces, candidates)
    print("capture %.0f s, %d candidate groups" % (time.perf_counter() - t0, len(candidates)),
          flush=True)

    policy = surface_settings({})
    t0 = time.perf_counter()
    try:
        result = cad_cells.tessellate(candidates, pos, tri, 1.0, policy)
    except Exception as exc:
        print("PAVING REFUSED after %.0f s: %s: %s"
              % (time.perf_counter() - t0, type(exc).__name__, exc), flush=True)
        return 2
    print("paving %.0f s" % (time.perf_counter() - t0), flush=True)

    p, t, n, record, runs, seams = result[:6]
    cells = 0
    kinds = {}
    for run in runs:
        kinds[run[0]] = kinds.get(run[0], 0) + 1
        if run[0] == "plane_cells":
            cells += len(run[3])
        elif run[0] == "grid":
            cells += (run[1] + 1) // 2
        else:
            cells += run[1]
    print("result %d triangles / %d vertices, %d runs %s" % (len(t), len(p), len(runs), kinds),
          flush=True)
    print("polygon bound for the guard: %d (source triangles %d)" % (cells, len(tri)), flush=True)
    print("cad parameters: %s" % {k: v for k, v in list(record.get("cad_parameters", {}).items())[:6]},
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

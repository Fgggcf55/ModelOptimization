"""Per-face triangles at one step, next to what MoI made of the same face."""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import numpy as np
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

# MoI's own export of the same 31 faces, one STEP root each: polygons per face.
MOI = {
    1: 9, 2: 9, 3: 10, 4: 13, 5: 13, 6: 10, 7: 13, 8: 13, 9: 13, 10: 13,
    11: 14, 12: 8, 13: 6, 14: 7, 15: 7, 16: 14, 17: 8, 18: 6, 19: 7,
    20: 1, 21: 18, 22: 17, 23: 15, 24: 77, 25: 77, 26: 13, 27: 15, 28: 13,
    29: 18, 30: 17, 31: 7,
}


def main():
    angle = float(sys.argv[1]) if len(sys.argv) > 1 else 12.0
    doc, label = cad_source.read_definition(STORE / "9.xbf")
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    policy = (angle, 0.0, 35.0)
    counts, estimate = C._grid_counts(faces, edges, policy, 240000, {})
    samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
    print(" id  kind      u    v    tris   quads  moi  over")
    total = 0
    for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
        if sides:
            p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
            kind = "grid"
            uv = (sides[2]["cells"], sides[0]["cells"])
        elif sides is None:
            p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
            kind = "trim"
            uv = (0, 0)
        else:
            out = C._plane_mesh(surf, rev, loops, samples)
            p, t, n = out[0], out[1], out[2]
            kind = "plane"
            uv = (0, 0)
        tris = len(t)
        total += tris
        moi = MOI.get(i + 1, 0)
        quads = (tris + 1) // 2 if kind != "plane" else 0
        asp = np.array([0.0])
        if tris:
            P = np.asarray(p)
            T = np.asarray(t)
            e = np.stack([np.linalg.norm(P[T[:, 1]] - P[T[:, 0]], axis=1),
                          np.linalg.norm(P[T[:, 2]] - P[T[:, 1]], axis=1),
                          np.linalg.norm(P[T[:, 0]] - P[T[:, 2]], axis=1)], 1)
            asp = e.max(1) / np.maximum(e.min(1), 1e-9)
        print("%3d  %-6s %4d %4d  %6d  %5d  %3d  %s  asp50 %.1f p90 %.1f >8 %d"
              % (i + 1, kind, uv[0], uv[1], tris, quads, moi,
                 "%.1fx" % (quads / moi) if moi else "-",
                 float(np.median(asp)), float(np.percentile(asp, 90)), int((asp > 8).sum())))
    print("total tris", total)


if __name__ == "__main__":
    main()

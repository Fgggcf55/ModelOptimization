"""Is the 31.6 mm on face 23 a phase error between its two long edges?

    python tests/_scratch/twist23.py [def] [face ...]

§100.6 says the worst cell is 409 mm wide with only 8.5 mm of bow inside it, yet
its triangles sit 31.6 mm off the surface.  A quad whose four corners are all on
the surface cannot leave it by more than the surface's own bend inside it, so
something else is going on.  This probe reads each corner's *surface* parameter:

* rows 0 and 1 are the two long edges, each divided by its own arc length, so
  corner i of one row and corner i of the other need not sit at the same u;
* the cell is cut along a diagonal of that skewed quad, which is a chord across
  the strip, not a chord along it.

It then rebuilds the same cells with one u set for both rows (the surface's own
iso correspondence) and reports what the deviation would be, which is the whole
question: is the 31.6 the layout, or the geometry?
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [23, 27]


def gap(points, surface):
    out = np.empty(len(points))
    for i, p in enumerate(points):
        projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), surface)
        out[i] = projection.LowerDistance() if projection.NbPoints() else np.inf
    return out


def probes_of(cells, surface):
    """Worst distance per cell; ``cells`` is (n, 4, 3) corner quads."""
    out = []
    for quad in cells:
        pts = [quad.mean(0)] + [(quad[j] + quad[(j + 1) % 4]) * 0.5 for j in range(4)]
        out.append(gap(np.asarray(pts), surface).max())
    return np.asarray(out)


def main():
    doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
    samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

    for fi in WANT:
        surf, bounds, rev, loops, sides = faces[fi - 1]
        surface = surf.Surface().Surface()
        pos, tri, normal = C._grid_mesh(surf, bounds, rev, sides, samples)
        pos = np.asarray(pos, dtype=float)
        nu, nv = sides[2]["cells"], sides[0]["cells"]
        u0, u1, v0, v1 = (float(b) for b in bounds)
        print("\nface %d: %d u x %d v cells, %d triangles, u %.4f..%.4f v %.4f..%.4f"
              % (fi, nu, nv, len(tri), u0, u1, v0, v1))

        # Corner grid, rebuilt from the mesh itself: the cell (r, k) is triangles
        # 2c and 2c+1, whose six vertices are the quad's four corners plus one
        # repeat of the diagonal's ends.
        quads = []
        for c in range(len(tri) // 2):
            six = pos[tri[2 * c:2 * c + 2].ravel()]
            # The pair shares one edge, so six vertices over four points.
            _, first = np.unique(np.round(six, 3), axis=0, return_index=True)
            corners = six[np.sort(first)]
            if len(corners) != 4:
                quads.append(None)
                continue
            # Order them around the quad by angle about their centre in the
            # parameter plane, which is monotone for a grid cell.
            uvs = np.asarray(C._surface_uv(surf, bounds, [np.asarray(corners)])[0])
            centre = uvs.mean(0)
            ang = np.arctan2(uvs[:, 1] - centre[1], uvs[:, 0] - centre[0])
            quads.append(np.asarray(corners)[np.argsort(ang)])

        bad = [i for i, q in enumerate(quads) if q is None]
        print("  cells %d, unreadable %d" % (len(quads), len(bad)))
        if bad:
            continue
        A = pos[tri]
        inside = np.concatenate(
            [A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1
        )
        d = gap(inside.reshape(-1, 3), surface).reshape(len(tri), -1)
        per = d.max(1)
        print("  triangle deviation: p50 %.2f p90 %.2f p99 %.2f max %.2f"
              % tuple(np.percentile(per, [50, 90, 99, 100])))
        for t in np.argsort(-per)[:3]:
            c, half = divmod(int(t), 2)
            print("   tri %d (cell %d, half %d) dev %6.2f" % (t, c, half, per[t]))
            for j in range(4):
                print("      probe %d dist %6.2f" % (j, d[t, j]))
        cell = probes_of(np.asarray(quads), surface)
        order = np.argsort(-cell)[:5]
        print("  cell deviation: p50 %.2f p90 %.2f max %.2f"
              % tuple(np.percentile(cell, [50, 90, 100])))

        # The u of each corner, per row, read off the projections.
        for c in order:
            q = quads[c]
            uvs = np.asarray(C._surface_uv(surf, bounds, [q])[0])
            r, k = divmod(int(c), nu)
            print("  cell r%02d c%02d  dev %6.2f mm" % (r, k, cell[c]))
            for j in range(4):
                print("     corner %d  u %.6f  v %.6f  |x| %.1f" % (j, uvs[j, 0], uvs[j, 1],
                                                                   np.linalg.norm(q[j])))
            # u mismatch between the two rows at this column
            us = np.sort(uvs[:, 0])
            print("     u spread %.6f of %.6f = %.2f%%"
                  % (us[-1] - us[0], u1 - u0, 100 * (us[-1] - us[0]) / (u1 - u0)))

        # The same cells with one u set: take the u of the corners on the v0 row
        # (or the v1 row) and evaluate the surface there for both rows.
        for pick, name in ((v0, "v0 row"), (v1, "v1 row")):
            aligned = []
            for c in range(len(quads)):
                q = quads[c]
                uvs = np.asarray(C._surface_uv(surf, bounds, [q])[0])
                near = np.abs(uvs[:, 1] - pick) < 0.5 * (v1 - v0)
                us = np.sort(uvs[near, 0])
                us = np.array([us[0], us[-1]])
                quad = []
                for u in us:
                    for v in (v0, v1):
                        quad.append(C._surface_points(surf, [u], [v], rev)[0][0])
                aligned.append(np.asarray(quad))
            dev = probes_of(np.asarray(aligned), surface)
            print("  one u set (%s): p50 %.2f p90 %.2f max %.2f"
                  % (name, *np.percentile(dev, [50, 90, 100])))


if __name__ == "__main__":
    main()

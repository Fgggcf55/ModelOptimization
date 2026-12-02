"""Where the needles on a trim face come from: boundary or interior?

For one face, print the aspect distribution, and for the worst triangles how many
of their vertices are trim boundary points and how the edges compare.
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import numpy as np
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")


def main():
    which = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    angle = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
    doc, label = cad_source.read_definition(STORE / "9.xbf")
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    policy = (angle, 0.0, 35.0)
    counts, _ = C._grid_counts(faces, edges, policy, 240000, {})
    samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
    surf, bounds, rev, loops, sides = faces[which - 1]
    p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
    P, T = np.asarray(p), np.asarray(t)
    e = np.stack([np.linalg.norm(P[T[:, 1]] - P[T[:, 0]], axis=1),
                  np.linalg.norm(P[T[:, 2]] - P[T[:, 1]], axis=1),
                  np.linalg.norm(P[T[:, 0]] - P[T[:, 2]], axis=1)], 1)
    asp = e.max(1) / np.maximum(e.min(1), 1e-9)
    print("face %d: %d tris, %d verts, aspect p50 %.1f p90 %.1f max %.1f"
          % (which, len(T), len(P), np.median(asp), np.percentile(asp, 90), asp.max()))
    # how many vertices are on the trim boundary
    chains = []
    for loop in loops:
        pieces = [samples[k][::-1] if r else samples[k] for k, r in loop]
        chains.append(np.vstack([q if not i else q[1:] for i, q in enumerate(pieces)]))
    ring = np.vstack(chains)
    d = ((P[:, None, :] - ring[None, :, :]) ** 2).sum(-1)
    on = d.min(1) < 1e-12
    print("boundary verts %d of %d" % (int(on.sum()), len(P)))
    print("edge length median %.3f  p10 %.3f  p90 %.3f"
          % (np.median(e), np.percentile(e, 10), np.percentile(e, 90)))
    worst = np.argsort(-asp)[:12]
    print("\n worst triangles (edges, aspect, boundary count)")
    for i in worst:
        print("  %8.2f %8.2f %8.2f  asp %6.1f  bnd %d"
              % (*e[i], asp[i], int(on[T[i]].sum())))
    print("\n aspect histogram")
    for lo, hi in ((1, 2), (2, 4), (4, 8), (8, 16), (16, 32), (32, 1e9)):
        m = (asp >= lo) & (asp < hi)
        print("  %5.0f-%-5.0f %4d  (median longest edge %.2f)"
              % (lo, hi, int(m.sum()), float(np.median(e[m].max(1))) if m.any() else 0))


if __name__ == "__main__":
    main()

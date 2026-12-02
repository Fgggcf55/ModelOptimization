"""For the faces the iso rescue moves to the grid: how concave is the domain?

    python tests/_scratch/rescue_cost.py 5 8
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))
STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    from forgebridge import cad_cells
    from forgebridge.cad_source import read_definition, shape_roots

    for ident in [int(x) for x in sys.argv[1:]]:
        doc, _l = read_definition(STORE / f"{ident}.xbf")
        tool, roots = shape_roots(doc)
        shape = tool.GetShape_s(roots.Value(1))
        faces, edges = cad_cells._faces(shape, tolerant=True)
        picked = []
        for i, (surf, bounds, rev, loops, sg) in enumerate(faces):
            if not sg:
                continue
            if not sg.get(0, {}).get("fitted") and not any(
                    e.get("fitted") for e in sg.values()):
                continue
            u0, u1, v0, v1 = bounds
            # sag of a full-v chord at a few u, and of a full-u chord at a few v
            worst_v = worst_u = 0.0
            for t in (0.1, 0.3, 0.5, 0.7, 0.9):
                u = u0 + (u1 - u0) * t
                a = np.asarray(surf.Value(u, v0).Coord())
                b = np.asarray(surf.Value(u, v1).Coord())
                m = np.asarray(surf.Value(u, (v0 + v1) * 0.5).Coord())
                worst_v = max(worst_v, float(np.linalg.norm(m - 0.5 * (a + b))))
                v = v0 + (v1 - v0) * t
                a = np.asarray(surf.Value(u0, v).Coord())
                b = np.asarray(surf.Value(u1, v).Coord())
                m = np.asarray(surf.Value((u0 + u1) * 0.5, v).Coord())
                worst_u = max(worst_u, float(np.linalg.norm(m - 0.5 * (a + b))))
            grid = 2 * sg[0]["cells"] * sg[2]["cells"]
            trim = sum(1 for loop in loops for _ in loop) + 2 * len(loops) - 4
            side_v = float(np.linalg.norm(
                np.asarray(surf.Value((u0 + u1) / 2, v0).Coord())
                - np.asarray(surf.Value((u0 + u1) / 2, v1).Coord())))
            picked.append((i, worst_v, worst_u, side_v, grid, trim))
        print("\ndef %d: %d rescued faces" % (ident, len(picked)))
        print("  %-5s %9s %9s %9s %8s %6s" % ("face", "sag_v", "sag_u", "side_v",
                                              "grid", "trim"))
        for row in sorted(picked, key=lambda r: -r[1])[:14]:
            print("  %-5d %9.3f %9.3f %9.2f %8d %6d" % row)
        if picked:
            g = sum(r[4] for r in picked)
            t = sum(r[5] for r in picked)
            print("  rescued total: grid %d vs trim %d (ratio %.1f)"
                  % (g, t, g / max(t, 1)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Distribution of the "how far off its own iso line" gap over def 5's trimmed
four-sided faces.  Decides whether ISO_FIT = 5e-3 is sitting inside a population
or on its edge.

    python tests/_scratch/def5_iso_gap.py 5 [bound]
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))
sys.path.insert(0, str(HERE))
STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"

from def5_rect import near_iso          # noqa: E402


def main():
    from forgebridge import cad_cells
    from forgebridge.cad_source import read_definition, shape_roots
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_FACE, TopAbs_FORWARD, TopAbs_REVERSED
    from OCP.TopoDS import TopoDS

    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    bound = float(sys.argv[2]) if len(sys.argv) > 2 else 0.05
    doc, _ = read_definition(STORE / f"{ident}.xbf")
    tool, roots = shape_roots(doc)
    shape = tool.GetShape_s(roots.Value(1))
    faces, edges = cad_cells._faces(shape, tolerant=True)
    raw = []
    it = TopExp_Explorer(shape, TopAbs_FACE)
    while it.More():
        raw.append(TopoDS.Face_s(it.Current().Oriented(TopAbs_FORWARD)))
        it.Next()

    trim = [i for i, f in enumerate(faces) if f[4] is None]
    rows = []
    for i in trim:
        surf, bounds, reverse, loops, sides = faces[i]
        if len(loops) != 1 or len(loops[0]) != 4:
            continue
        worst = 0.0
        for k, rev in loops[0]:
            e = TopoDS.Edge_s(edges.FindKey(k).Oriented(
                TopAbs_REVERSED if rev else TopAbs_FORWARD))
            got = near_iso(surf, bounds, e, raw[i])
            if got is None:
                worst = np.inf
                break
            worst = max(worst, got[0])
        rows.append((i, worst))
    d = np.array([w for _, w in rows])
    print("def %d: trim faces %d, four-sided %d" % (ident, len(trim), len(rows)))
    for lo, hi in ((0, 5e-3), (5e-3, 1e-2), (1e-2, 2e-2), (2e-2, 5e-2), (5e-2, np.inf)):
        sel = [(i, w) for i, w in rows if lo <= w < hi]
        print("  gap [%.1e, %.1e): %3d faces %s" % (
            lo, hi if np.isfinite(hi) else bound, len(sel),
            [i for i, _ in sel][:12] if len(sel) <= 12 else
            "%d..%d" % (len(sel), len(sel))))
    print("  p50 %.2e p90 %.2e max %.2e" % (
        float(np.median(d)), float(np.percentile(d, 90)), float(d.max())))


if __name__ == "__main__":
    main()

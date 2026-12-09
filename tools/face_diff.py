"""Per-face wiring diff: ForgeBridge cells against MoI polygons.

    ./runtime/python.exe tools/face_diff.py [def] [angle] [--json out.json]

`face_compare.py` in tests/_scratch stops at the first face that cannot be meshed, which
hides both the faces after it and the running total.  This wraps every face in a try/except,
so the table always has 31 rows: either the cell count and the ratio, or the exception.
That makes it the regression harness for "100% of MoI's paving": every change is judged by
this table plus the seven gates, not by the total alone.

The MoI side is the per-face polygon count recorded for the reference export
(`moi_face_counts.json`, 425 polygons on the 27 faces that mesh plus 56 on the four that do
not -> 481 in total).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

STORES = {9: "USSnathonjames01assem.glb.cad"}


def _ref(name):
    """Reference export wherever this checkout keeps it: repo copy first."""
    for base in ("tests/_oracle", "D:/moi_capture/_oracle", "tests/_scratch/_out"):
        path = Path(base) / name
        if path.exists():
            return str(path)
    return str(Path("tests/_oracle") / name)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("definition", nargs="?", type=int, default=9)
    ap.add_argument("angle", nargs="?", type=float, default=12.0)
    ap.add_argument("--counts", default=_ref("moi_face_counts.json"))
    ap.add_argument("--obj", default=_ref("hull4_moi.obj"))
    ap.add_argument("--owner", default=_ref("moi_owner.json"))
    ap.add_argument("--fallback", action="store_true",
                    help="mesh a face by the trim path when the grid refuses it")
    ap.add_argument("--json")
    ns = ap.parse_args()

    store = Path("tests/runs/hull4/out") / STORES[ns.definition]
    _doc, label = cad_source.read_definition(store / ("%d.xbf" % ns.definition))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, _est = C._grid_counts(faces, edges, (ns.angle, 0.0, 35.0), 480000, {})
    samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
    moi = json.loads(Path(ns.counts).read_text(encoding="utf-8"))

    # MoI's polygon count is not comparable with ours: it emits n-gons (4 to 64
    # vertices on Hull4), while a trim or plane face here contributes triangles.
    # Triangulating MoI's polygons (nv - 2 each) and reading it per face makes the
    # two numbers the same kind of thing; face 20 is a single 64-gon, not one cell
    # against our thirty-two.
    moi_tri = {}
    try:
        owner = json.loads(Path(ns.owner).read_text(encoding="utf-8"))["owner"]
        poly = 0
        for line in open(ns.obj, encoding="utf-8", errors="ignore"):
            if not line.startswith("f "):
                continue
            vertices = len(line.split()) - 1
            if poly < len(owner) and owner[poly] >= 0:
                face_id = owner[poly] + 1
                moi_tri[face_id] = moi_tri.get(face_id, 0) + max(0, vertices - 2)
            poly += 1
    except OSError:
        moi_tri = {}

    rows = []
    print("%4s %-6s %6s %6s %7s %6s %6s %7s  %s"
          % ("face", "kind", "ours", "MoI", "ratio", "ourTri", "moiTri", "triR", "note"))
    total = total_moi = total_tris = total_moi_tris = 0
    failed = []
    for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
        want = int(moi.get(str(i + 1), 0))
        row = {"face": i + 1, "moi": want}
        try:
            if sides:
                try:
                    p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
                except C.UnsupportedSurface:
                    # The grid refused this face (usually a fitted side that does
                    # not lie on its bound).  Measuring it as unmade hides both the
                    # triangles it would cost and the fact that the trim path can
                    # still draw it; with --fallback the table covers all 31 faces.
                    if not ns.fallback:
                        raise
                    p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
                    cells = len(t) / 2.0
                    kind = "grid->trim"
                else:
                    cells = sides[2]["cells"] * sides[0]["cells"]
                    kind = "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
            elif sides is None:
                p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
                cells = len(t) / 2.0
                kind = "trim"
            else:
                p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
                cells = len(t) / 2.0
                kind = "plane"
            p = np.asarray(p, float) / 1000.0
            a = p[t]
            area = 0.5 * np.linalg.norm(np.cross(a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]), axis=1).sum()
            total += cells
            total_moi += want
            tris = len(t)
            moi_tris = moi_tri.get(i + 1, 0)
            total_tris += tris
            total_moi_tris += moi_tris
            row.update(kind=kind, ours=cells, ratio=cells / max(want, 1),
                       cell_area=area / max(cells, 1), tris=tris, moi_tris=moi_tris,
                       tri_ratio=tris / max(moi_tris, 1))
            print("%4d %-6s %6.0f %6d %7.2f %6d %6d %7.2f  ok"
                  % (i + 1, kind, cells, want, cells / max(want, 1), tris, moi_tris,
                     tris / max(moi_tris, 1)))
        except Exception as exc:  # noqa: BLE001 - a refusal is a row, not a crash
            failed.append(i + 1)
            row.update(error="%s: %s" % (type(exc).__name__, str(exc).splitlines()[0][:110]))
            total_moi_tris += moi_tri.get(i + 1, 0)
            print("%4d %-6s %6s %6d %7s %6s %6d %7s  FAIL %s"
                  % (i + 1, "?", "-", want, "-", "-", moi_tri.get(i + 1, 0), "-",
                     row["error"]))
        rows.append(row)

    print()
    print("meshed %d/%d faces, cells %d vs MoI %d, ratio %.2f"
          % (len(faces) - len(failed), len(faces), total, total_moi, total / max(total_moi, 1)))
    print("triangles %d vs MoI %d, ratio %.2f   <- the honest metric (n-gons triangulated)"
          % (total_tris, total_moi_tris, total_tris / max(total_moi_tris, 1)))
    if failed:
        print("failed faces:", failed)
    if ns.json:
        Path(ns.json).write_text(json.dumps({"angle": ns.angle, "rows": rows,
                                             "cells": total, "moi": total_moi,
                                             "tris": total_tris,
                                             "moi_tris": total_moi_tris},
                                            ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

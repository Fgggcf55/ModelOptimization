"""Per-face triangle ledger: ours against MoI's, both counted in triangles.

    python tests/_scratch/tri_ledger.py [def] [angle]

``moi_per_face.py`` counts MoI's *polygons* (481 for the part), and
``perface9.py`` prints our triangles next to that polygon count -- two different
units, so the "over" column there is not a triangle ratio.  This probe puts both
sides in triangles: MoI's polygons are fanned the way a GLB fans them (k-gon ->
k-2 triangles), ours come from the same three meshers the product calls.

The point is the V0 budget: which faces carry the +220 and whether any face
outside them has anything left to give.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}

F = []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
owner = json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"]

moi_tris, moi_polys = {}, {}
for i, f in enumerate(F):
    k = owner[i]
    if k < 0:
        continue
    moi_tris[k] = moi_tris.get(k, 0) + len(f) - 2
    moi_polys[k] = moi_polys.get(k, 0) + 1

print("%4s %-6s %8s %8s %8s %8s %7s"
      % ("face", "kind", "ourCells", "ourTris", "moiPolys", "moiTris", "delta"))
tot = [0, 0, 0, 0]
rows = []
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        kind = "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
        cells = sides[2]["cells"] * sides[0]["cells"]
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        kind, cells = "trim", len(t) / 2.0
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        kind, cells = "plane", len(t) / 2.0
    mt, mp = moi_tris.get(i, 0), moi_polys.get(i, 0)
    d = len(t) - mt
    print("%4d %-6s %8.0f %8d %8d %8d %+7d" % (i + 1, kind, cells, len(t), mp, mt, d))
    tot = [tot[0] + cells, tot[1] + len(t), tot[2] + mp, tot[3] + mt]
    rows.append((i + 1, kind, len(t), mt, d))

print("%4s %-6s %8.0f %8d %8d %8d %+7d"
      % ("sum", "", tot[0], tot[1], tot[2], tot[3], tot[1] - tot[3]))
top = sorted(rows, key=lambda r: -r[4])[:5]
bot = sorted(rows, key=lambda r: r[4])[:5]
print("worst five: %s" % ", ".join("face %d %+d" % (r[0], r[4]) for r in top))
print("best  five: %s" % ", ".join("face %d %+d" % (r[0], r[4]) for r in bot))
plates = [23, 24, 25, 26, 27, 28]
print("plates 23-28 %+d, everything else %+d"
      % (sum(r[4] for r in rows if r[0] in plates),
         sum(r[4] for r in rows if r[0] not in plates)))

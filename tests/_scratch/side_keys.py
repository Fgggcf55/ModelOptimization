"""Dump one face's four sides with their edge keys and final counts.

    python tests/_scratch/side_keys.py <def> <face> [face ...]

Used to find out *which* edge counts make a side wider under a switch: the
stage dump (`FB_DEBUG_CELLS`) says a side went 4 -> 8, not which key carries it.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

DEF = int(sys.argv[1])
WANT = [int(x) for x in sys.argv[2:]] or [3]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, extras)

for fi in WANT:
    surf, bounds, rev, loops, sides = faces[fi - 1]
    if not sides:
        print("face %d: no grid sides" % fi)
        continue
    print("face %d  u=%d v=%d" % (fi, sides[2]["cells"], sides[0]["cells"]))
    for si in (0, 1, 2, 3):
        entry = sides[si]
        keys = [key for key, _ in entry["segs"]]
        print("  side %d cells=%-3d pole=%-5s breaks=%-4s keys=%s counts=%s"
              % (si, entry["cells"], entry["pole"],
                 "-" if "breaks" not in entry else len(entry["breaks"]),
                 keys, [counts.get(k) for k in keys]))

print("edges: %d  faces: %d" % (edges.Size(), len(faces)))

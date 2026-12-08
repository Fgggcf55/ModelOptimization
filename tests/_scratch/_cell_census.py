"""Census: MoI's cell count per face against the two counts our rule reads.

MoI emits one polygon per cell (`sum(nv-2)` is the face's triangle count), so the
reference export gives its cell count exactly.  Four rounds of face-by-face tuning
(150-152) kept guessing that number from turn and sag; this prints the whole table at
once so the law can be fitted instead of guessed.

    python tests/_scratch/_cell_census.py [def] [angle]
"""
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
OBJ = Path("D:/moi_capture/_oracle/hull4_moi.obj")
OWNER = Path("tests/_scratch/_out/moi_owner.json")

owner = np.asarray(json.loads(OWNER.read_text(encoding="utf-8"))["owner"])
sizes = []
for line in OBJ.open(encoding="utf-8", errors="ignore"):
    if line.startswith("f "):
        sizes.append(len(line.split()) - 1)
by_face = collections.defaultdict(list)
for index, count in enumerate(sizes):
    if index < len(owner):
        by_face[int(owner[index])].append(count)

_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
extras = {}
faces, edges = C._faces(shape, tolerant=True)
counts, _estimate = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 119592, extras)

print("%4s %7s %7s %7s %8s %8s %6s" % ("face", "MoIcells", "cells", "delta", "u_rule", "v_rule", "kind"))
totals = [0, 0]
for face in range(1, len(faces) + 1):
    surf, bounds, reverse, loops, sides = faces[face - 1]
    moi = len(by_face.get(face - 1, []))
    kind = "grid" if sides else ("plane" if sides is not None else "trim")
    ours = sides[2]["cells"] * sides[0]["cells"] if sides else 0
    try:
        u_rule = C._axis_count(surf, bounds, 0, (ANGLE, 0.0, 35.0), 119592)
        v_rule = C._axis_count(surf, bounds, 1, (ANGLE, 0.0, 35.0), 119592)
    except Exception:
        u_rule = v_rule = -1
    if kind == "grid":
        totals[0] += moi
        totals[1] += ours
    print("%4d %7d %7d %+7d %8d %8d %6s"
          % (face, moi, ours, ours - moi if ours else 0, u_rule, v_rule, kind))
print("grid faces: MoI cells %d, ours %d" % tuple(totals))

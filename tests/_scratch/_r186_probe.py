"""Round 186 probe: why do the remaining faces sit where they do?

One load of def 9, then for every face in WANT print what the paver decided:
the settled cell counts on each of its four sides, the samples each side carries,
the axis formula's own reading, and -- when the face is paved as a band -- the
ring sizes the band emits.  Read-only: nothing here writes into the mesh.

    python tests/_scratch/_r186_probe.py [def] [angle] [face,face,...]
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
WANT = ([int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3
        else [3, 4, 6, 7, 20, 24, 25, 29])
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
POLICY = (ANGLE, 0.0, 35.0)
BUDGET = 119592

_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
classes = {}
faces, edges = C._faces(shape, tolerant=True, classes=classes)
extras = {}
counts, _estimate = C._grid_counts(faces, edges, POLICY, BUDGET, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k))
           for k, n in counts.items()}


def side_name(index):
    return "uv"[index // 2] + ("lo" if index % 2 == 0 else "hi")


print("== settled edge counts ==")
for fi, (surf, bounds, _r, _l, sides) in enumerate(faces):
    if fi + 1 not in WANT:
        continue
    print("face %2d sides %s u[%.4f,%.4f] v[%.4f,%.4f]"
          % (fi + 1, "grid" if sides else "trim", bounds[0], bounds[1],
             bounds[2], bounds[3]))
    if sides:
        for k in sorted(sides):
            entry = sides[k]
            print("   side %d %-5s cells %2d pole %d band %d segs %s counts %s"
                  % (k, side_name(k), entry["cells"], entry["pole"],
                     entry.get("band", False),
                     [key for key, _ in entry["segs"]],
                     [counts.get(key) for key, _ in entry["segs"]]))
    else:
        for li, loop in enumerate(_l):
            print("   loop %d: %s" % (li, [(key, counts.get(key),
                                           len(samples[key]),
                                           int(inv)) for key, inv in loop]))
    for axis in (0, 1):
        try:
            need = C._axis_count(surf, bounds, axis, POLICY, BUDGET)
        except Exception as exc:  # noqa: BLE001
            need = "err:%s" % exc
        print("   axis %s own count %s" % ("uv"[axis], need))

print("== band decisions ==")
for fi, (surf, bounds, reverse, loops, sides) in enumerate(faces):
    if fi + 1 not in WANT:
        continue
    known = classes.get(fi) or {}
    if sides:
        straight = [C._is_straight_row(surf, bounds, a, ANGLE) for a in (0, 1)]
        axis = None
        if straight[0] != straight[1]:
            axis = 0 if straight[1] else 1
        if axis is None:
            print("face %2d grid, no straight axis" % (fi + 1))
            continue
        cells = int(sides.get(2 if axis == 0 else 0, {}).get("cells", 0) or 0)
        try:
            sag = C._band_cell_sag(surf, bounds, axis, cells) if cells else None
        except Exception as exc:  # noqa: BLE001
            sag = "err:%s" % exc
        print("face %2d grid band axis %d cells %d sag %s (budget %.1f)"
              % (fi + 1, axis, cells, sag, C._BAND_SAG_MM))
        if cells <= 1:
            continue
        p, t, n, rows = C._band_mesh(surf, bounds, reverse, loops,
                                     {k: v.copy() for k, v in samples.items()},
                                     known, axis, cells, exact_bounds=True)
    else:
        try:
            across = [C._axis_count(surf, bounds, a, POLICY, BUDGET) for a in (0, 1)]
        except Exception as exc:  # noqa: BLE001
            print("face %2d trim axis err %s" % (fi + 1, exc))
            continue
        print("face %2d trim axis counts %s classes %s"
              % (fi + 1, across, sorted(set(v for v in known.values() if v is not None))))
        if min(across) != 1 or max(across) <= 1:
            continue
        axis = 0 if across[1] == 1 else 1
        cells = int(max(across))
        p, t, n, rows = C._band_mesh(surf, bounds, reverse, loops,
                                     {k: v.copy() for k, v in samples.items()},
                                     known, axis, cells)
    print("   -> %d verts %d tris rows %s" % (len(p), len(t), rows))

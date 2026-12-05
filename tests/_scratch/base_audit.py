"""Which side disagrees with its own edge samples once ``FB_PAVE_BASE`` runs.

    python tests/_scratch/base_audit.py [def]

``_pave_base`` writes ``counts[key]`` and ``entry["cells"]`` before
``_net_bisect`` runs, so a side may end up carrying a different count from the
edge it sits on.  ``_grid_mesh`` then raises ``side N union mismatch``.  This
prints, per offending side, the key, the count, the base, and every face-side
that reads the key -- so the cause is visible instead of guessed.
"""
import os
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 6
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}

users = {}
for fi, (_, _, _, _, sides) in enumerate(faces):
    if not sides:
        continue
    for si, entry in sides.items():
        for key, _ in entry["segs"]:
            users.setdefault(key, []).append((fi + 1, si, entry["cells"], len(entry["segs"])))

bad = 0
for fi, (_, _, _, _, sides) in enumerate(faces):
    if not sides:
        continue
    for si, entry in sides.items():
        want = sum(counts.get(key, 0) for key, _ in entry["segs"]) if len(entry["segs"]) == 1 \
            else sum(counts.get(key, 0) for key, _ in entry["segs"]) - len(entry["segs"]) + 1
        got = len(samples[entry["segs"][0][0]]) if len(entry["segs"]) == 1 else None
        flag = ""
        # A side of n cells sits on n+1 samples; anything else is the mismatch
        # _grid_mesh raises about.
        ok = got is None or got == entry["cells"] + 1
        if not ok:
            flag = "  <-- side %d reads %d cells, edge has %d samples" % (si, entry["cells"], got)
        if not ok:
            bad += 1
            key = entry["segs"][0][0]
            print("face %d side %d cells=%d  count=%d  edge_samples=%d%s"
                  % (fi + 1, si, entry["cells"], counts.get(key, 0), got, flag))
            print("   key %d users: %s" % (key, users.get(key)))
print("mismatching sides: %d" % bad)

# 1b. Plain per-face side dump for the faces that move.
for fi, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides:
        continue
    if fi + 1 in (3, 4, 30, 37, 38):
        print("FACE %d  %s" % (fi + 1, " ".join(
            "s%d=%d/%d" % (si, entry["cells"], len(entry["segs"]))
            for si, entry in sides.items())))

# 2. Ask each face to mesh itself; the one that raises gets a full dump.
for fi, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides:
        continue
    try:
        C._grid_mesh(surf, bounds, rev, sides, samples)
    except C.UnsupportedSurface as exc:
        print("")
        print("face %d raises: %s" % (fi + 1, exc))
        for si, entry in sides.items():
            lens = [len(samples[key]) for key, _ in entry["segs"]]
            print("  side %d cells=%d pole=%s segs=%d keys=%s samples=%s breaks=%s"
                  % (si, entry["cells"], entry["pole"], len(entry["segs"]),
                     [key for key, _ in entry["segs"]], lens,
                     None if "breaks" not in entry else len(entry["breaks"])))
        break

"""Fast, single-face view of the centre-line paving plus its weld.

    plane_weld.py <part.stp> [face_index] [--ref]

Builds the cells of one multi-hole planar face straight from the opening centre
lines, welds them the way the export does, and prints the resulting rings.  With
``--ref`` it also prints the reference cells of the same face for comparison.
Loading the part and building one face takes a second, against a minute for a
full conversion, so this is the loop to tune the weld in.
"""

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from OCP.STEPControl import STEPControl_Reader  # noqa: E402

from forgebridge import cad_cells  # noqa: E402

from ring_match import plane_rings, simplify  # noqa: E402


def area(q):
    x, y = q[:, 0], q[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)))


def boxes(rings, tag):
    rings = [simplify(r) for r in rings]
    rings.sort(key=lambda q: (-round(float(q[:, 1].min()), 1), float(q[:, 0].min())))
    print("--- %s: %d cells" % (tag, len(rings)))
    for q in rings:
        print("  n=%-3d u %8.2f..%8.2f  v %8.2f..%8.2f  area %8.1f"
              % (len(q), q[:, 0].min(), q[:, 0].max(), q[:, 1].min(), q[:, 1].max(), area(q)))
    return {(round(float(q[:, 0].min())), round(float(q[:, 0].max())),
             round(float(q[:, 1].min())), round(float(q[:, 1].max()))) for q in rings}


def main():
    src = sys.argv[1]
    reader = STEPControl_Reader()
    reader.ReadFile(src)
    reader.TransferRoots()
    shape = reader.OneShape()
    entries, edges = cad_cells._faces(shape, tolerant=True)
    wanted = None
    if len(sys.argv) > 2 and sys.argv[2].isdigit():
        wanted = int(sys.argv[2])
    best = None
    for index, (surf, bounds, reverse, loops, sides) in enumerate(entries):
        if sides or len(loops) < 2:
            continue
        if wanted is not None and index != wanted:
            continue
        if best is None or len(loops) > best[0]:
            best = (len(loops), index, surf, bounds, reverse, loops)
    if best is None:
        print("no multi-hole plane")
        return
    _, index, surf, bounds, reverse, loops = best
    keys = [k for loop in loops for k, _ in loop]
    samples = {k: cad_cells._edge_samples(edges.FindKey(k), 4) for k in keys}
    rings3d = [
        np.vstack([(samples[k][::-1] if rev else samples[k])[:-1] for k, rev in loop])
        for loop in loops
    ]
    holes = cad_cells._plane_loops(surf, rings3d)[1]
    pos, tri, nrm, _ = cad_cells._plane_mesh(surf, reverse, loops, samples)
    plane_uv = cad_cells._plane_uv(surf, pos)
    low, high = plane_uv.min(axis=0), plane_uv.max(axis=0)
    print("holes: %d, v range %.2f..%.2f"
          % (len(holes), min(float(h[:, 1].min()) for h in holes),
             max(float(h[:, 1].max()) for h in holes)))
    lines = cad_cells._centre_lines(holes)
    print("face %d: %d loops, domain u %.2f..%.2f v %.2f..%.2f, %d tri"
          % (index, len(loops), low[0], high[0], low[1], high[1], len(tri)))
    if lines is None:
        print("no centre lines")
        return
    print("lines u %s" % np.round(lines[0], 2).tolist())
    print("lines v %s" % np.round(lines[1], 2).tolist())
    cells = cad_cells._rim_cells(holes, low, high, lines=lines)
    if cells is None:
        print("no cells")
        return
    rings = cells[0]
    print("fine cells %d" % len(rings))
    mine = boxes(rings, "fine")
    weld = cad_cells._merge_cell_rings(rings)
    got = boxes(weld, "welded")
    if "--ref" in sys.argv:
        ref = sys.argv[sys.argv.index("--ref") + 1]
        axis = int(sys.argv[sys.argv.index("--ref") + 2])
        level = float(sys.argv[sys.argv.index("--ref") + 3])
        theirs = [simplify(r) for r in plane_rings(ref, 1.0, level, axis)]
        print("--- reference: %d cells, areas %s"
              % (len(theirs), [round(area(q)) for q in
                               sorted(theirs, key=area, reverse=True)]))
        print("--- welded:    %d cells, areas %s"
              % (len(weld), [round(area(q)) for q in
                             sorted(weld, key=area, reverse=True)]))
        lo, hi = plane_uv.min(axis=0), plane_uv.max(axis=0)
        ru = [min(float(q[:, 0].min()) for q in theirs), max(float(q[:, 0].max()) for q in theirs)]
        rv = [min(float(q[:, 1].min()) for q in theirs), max(float(q[:, 1].max()) for q in theirs)]
        best = (0, None)
        for flip_u in (False, True):
            for flip_v in (False, True):
                def conv(q):
                    out = np.array(q, dtype=float)
                    out[:, 0] = (ru[1] - (out[:, 0] - lo[0])) if flip_u else (ru[0] + (out[:, 0] - lo[0]))
                    out[:, 1] = (rv[1] - (out[:, 1] - lo[1])) if flip_v else (rv[0] + (out[:, 1] - lo[1]))
                    return out
                mine = [simplify(conv(q)) for q in weld]
                want = {(round(float(q[:,0].min())), round(float(q[:,0].max())),
                         round(float(q[:,1].min())), round(float(q[:,1].max()))) for q in theirs}
                got = {(round(float(q[:,0].min())), round(float(q[:,0].max())),
                        round(float(q[:,1].min())), round(float(q[:,1].max()))) for q in mine}
                near = len({(round(a/0.5), round(b/0.5), round(c/0.5), round(d/0.5)) for a,b,c,d in got}
                           & {(round(a/0.5), round(b/0.5), round(c/0.5), round(d/0.5)) for a,b,c,d in want})
                if near > best[0]:
                    best = (near, (flip_u, flip_v))
                print("  map u%s v%s: exact %d, within 0.5 mm %d / %d"
                      % ("flip" if flip_u else "same", "flip" if flip_v else "same",
                         len(got & want), near, len(want)))
        print("best mapping %s" % (best[1],))


main()

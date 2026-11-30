"""Explain a zero ring score: pair our rings with the reference rings.

``ring_match_auto.py`` reports how many rings are identical, which is enough to
tell pass from fail but not enough to say why.  This prints, for the largest
planar layer, every ring of both models with its vertex count, area and centre,
and pairs them by nearest centre so the difference is readable: a cell offset by
half a pitch, a cell split in two, or a ring that differs only along a curved
outline all look completely different here.

    ring_why.py <ours.fbx> <ref.obj> [layer-index] [scale]
"""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from ring_match import canonical, simplify  # noqa: E402
from ring_match_auto import load_ours, planar_layers, rings_at  # noqa: E402
from wire_diff import read, weld  # noqa: E402


def area(ring):
    q = np.asarray(ring, dtype=float)
    x, y = q[:, 0], q[:, 1]
    return 0.5 * float((x * np.roll(y, -1) - y * np.roll(x, -1)).sum())


def describe(ring):
    q = np.asarray(ring, dtype=float)
    return len(q), abs(area(q)), q.mean(axis=0)


def pair(ours, ref):
    """Nearest-centre pairing, reported as one line per reference ring."""
    used = set()
    rows = []
    for target in ref:
        n, a, centre = describe(target)
        best = None
        for index, candidate in enumerate(ours):
            if index in used:
                continue
            cn, ca, cc = describe(candidate)
            distance = float(np.linalg.norm(cc - centre))
            if best is None or distance < best[0]:
                best = (distance, index, cn, ca, cc)
        if best is None:
            rows.append((centre, n, a, None))
            continue
        distance, index, cn, ca, cc = best
        used.add(index)
        rows.append((centre, n, a, (distance, cn, ca)))
    return rows


def main():
    ours_path, ref_path = sys.argv[1], sys.argv[2]
    layer = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    scale = float(sys.argv[4]) if len(sys.argv) > 4 else 1000.0
    ref_verts, ref_faces = weld(*read(ref_path))
    verts, faces = load_ours(ours_path, scale)
    verts = verts + (ref_verts.min(axis=0) - verts.min(axis=0))
    temp = Path(ours_path).with_name("_why_aligned.obj")
    with open(temp, "w", encoding="utf-8") as handle:
        for point in verts:
            handle.write("v %.6f %.6f %.6f\n" % tuple(point))
        for face in faces:
            handle.write("f " + " ".join(str(int(i) + 1) for i in face) + "\n")
    layers = planar_layers(ref_verts, ref_faces, 3)
    axis, level, _ = layers[layer]
    mine = [simplify(q) for q in rings_at(verts, faces, axis, level)]
    theirs = [simplify(q) for q in rings_at(ref_verts, ref_faces, axis, level)]
    print("layer %d: axis %d level %.3f   ours %d rings, ref %d rings"
          % (layer, axis, level, len(mine), len(theirs)))
    print("  ref(n, area, centre) -> ours(dcentre, n, area)  canonical-equal")
    shared = {canonical(q) for q in mine}
    for centre, n, a, hit in pair(mine, theirs):
        if hit is None:
            print("  ref %2d %9.2f (%7.2f,%7.2f) -> no partner" % (n, a, centre[0], centre[1]))
            continue
        distance, cn, ca = hit
        print(
            "  ref %2d %9.2f (%7.2f,%7.2f) -> d=%6.2f ours %2d %9.2f  ratio %5.2f"
            % (n, a, centre[0], centre[1], distance, cn, ca, ca / a if a else 0.0)
        )
    print("identical %d/%d" % (sum(1 for q in theirs if canonical(q) in shared), len(theirs)))


main()

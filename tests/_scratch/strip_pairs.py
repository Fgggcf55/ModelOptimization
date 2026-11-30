"""Where our paving cells fall inside MoI's, on the largest plane of a part.

The remaining gap on 221 is not the cell size (both sides agree on 6.5 x 13)
but the grain: MoI merges runs of neighbouring supercells into long strips
along the edge of the opening field, we keep them split.  This prints, per
reference ring, how many of our cell centres fall inside it, plus the shape of
both, so the merge rule can be read off the data instead of guessed.

    strip_pairs.py <ours.fbx> <ref.obj> [scale] [layer-index]
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ring_match import simplify  # noqa: E402
from ring_match_auto import load_ours, planar_layers, rings_at  # noqa: E402
from wire_diff import read, weld  # noqa: E402


def shoelace(q):
    q = np.asarray(q, dtype=float)
    return 0.5 * abs(float((q[:, 0] * np.roll(q[:, 1], -1) - q[:, 1] * np.roll(q[:, 0], -1)).sum()))


def centre(q):
    q = np.asarray(q, dtype=float)
    x, y = q[:, 0], q[:, 1]
    cross = x * np.roll(y, -1) - y * np.roll(x, -1)
    area = 0.5 * float(cross.sum())
    if abs(area) < 1e-12:
        return q.mean(0)
    return np.array([((x + np.roll(x, -1)) * cross).sum(),
                     ((y + np.roll(y, -1)) * cross).sum()]) / (6.0 * area)


def inside(point, ring):
    """Ray casting; the rings are simple polygons in the plane."""
    ring = np.asarray(ring, dtype=float)
    x, y = float(point[0]), float(point[1])
    a = np.roll(ring, 1, axis=0)
    b = ring
    cond = (a[:, 1] > y) != (b[:, 1] > y)
    if not np.any(cond):
        return False
    a, b = a[cond], b[cond]
    cross = a[:, 0] + (y - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
    return bool(np.count_nonzero(x < cross) % 2)


def size(q):
    q = np.asarray(q, dtype=float)
    return float(np.ptp(q[:, 0])), float(np.ptp(q[:, 1]))


def main():
    ours, ref = sys.argv[1], sys.argv[2]
    scale = float(sys.argv[3]) if len(sys.argv) > 3 else 1000.0
    layer = int(sys.argv[4]) if len(sys.argv) > 4 else 0

    ref_verts, ref_faces = weld(*read(ref))
    verts, faces = load_ours(ours, scale)
    verts = verts + (ref_verts.min(0) - verts.min(0))

    axis, level, area = planar_layers(ref_verts, ref_faces, 3)[layer]
    theirs = [simplify(q) for q in rings_at(ref_verts, ref_faces, axis, level)]
    mine = [simplify(q) for q in rings_at(verts, faces, axis, level)]
    print("axis %d level %.3f   ours %d rings  ref %d rings"
          % (axis, level, len(mine), len(theirs)))

    centres = [centre(q) for q in mine]
    claim = {}
    for index, ring in enumerate(theirs):
        holders = [k for k, c in enumerate(centres) if inside(c, ring)]
        claim[index] = holders

    loose = [k for k, c in enumerate(centres) if not any(inside(c, r) for r in theirs)]
    print("our cells inside some ref ring: %d / %d;  unclaimed: %d"
          % (len(centres) - len(loose), len(centres), len(loose)))

    order = sorted(claim, key=lambda i: (-len(claim[i]), -shoelace(theirs[i])))
    print()
    for i in order:
        ring = theirs[i]
        wx, wz = size(ring)
        c = centre(ring)
        marks = claim[i]
        print("ref %2d  area %7.1f  %5.2f x %5.2f  centre (%7.2f, %7.2f)  holds %d"
              % (i, shoelace(ring), wx, wz, c[0], c[1], len(marks)))
        for k in marks:
            ox, oz = size(mine[k])
            oc = centres[k]
            print("        ours %5.2f x %5.2f  area %6.1f  centre (%7.2f, %7.2f)"
                  % (ox, oz, shoelace(mine[k]), oc[0], oc[1]))

    print()
    print("ref strip shapes (>2:1):")
    for i in sorted(claim):
        wx, wz = size(theirs[i])
        if max(wx, wz) > 2.0 * min(wx, wz):
            c = centre(theirs[i])
            print("   ref %2d  %5.2f x %5.2f  centre (%7.2f, %7.2f)  holds %d"
                  % (i, wx, wz, c[0], c[1], len(claim[i])))


if __name__ == "__main__":
    main()

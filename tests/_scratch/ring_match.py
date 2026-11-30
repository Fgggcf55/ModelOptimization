"""Compare the plane cell rings of two models, ring for ring.

The segment-coverage metric is dominated by the opening outlines, which both
models get from CAD and therefore always agree on, so it reports 99% while the
partition itself is off by a whole half-pitch.  This compares what actually has
to match: the cell rings, as closed point loops.

A ring is canonicalised by rounding its points, rotating so the smallest point
comes first, and taking the direction that is lexicographically smaller — so two
rings compare equal exactly when they cut the same shape out of the plane.
"""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[2] / 'app'))

from wire_diff import read, weld  # noqa: E402


def plane_rings(path, scale, level, axis=1):
    verts, faces = read(path)
    if scale != 1.0:
        verts = verts * scale
        verts = verts[:, [0, 2, 1]] * np.array([1., 1., -1.])
    verts, faces = weld(verts, faces)
    rings = []
    for face in faces:
        pts = verts[list(face)]
        nxt = np.roll(pts, -1, axis=0)
        normal = np.cross(pts - pts.mean(0), nxt - pts.mean(0)).sum(axis=0)
        if np.linalg.norm(normal) <= 1e-12:
            continue
        if abs(normal[axis] / np.linalg.norm(normal)) < 0.98:
            continue
        if abs(float(pts[:, axis].mean()) - level) > 0.05:
            continue
        rings.append(pts[:, [0, 2]] if axis == 1 else pts[:, [0, 1]])
    return rings


def simplify(ring, tol=1e-3):
    """Drop points that sit on the straight line between their neighbours.

    A paving vertex in the middle of a straight run changes the vertex list but
    not the shape, and the export only cares about the shape.
    """
    q = np.asarray(ring, dtype=float)
    keep = np.ones(len(q), dtype=bool)
    changed = True
    while changed and keep.sum() > 3:
        changed = False
        idx = np.flatnonzero(keep)
        for k in range(len(idx)):
            a = q[idx[k - 1]]
            b = q[idx[k]]
            c = q[idx[(k + 1) % len(idx)]]
            ac = c - a
            length = np.linalg.norm(ac)
            if length <= 0:
                continue
            off = abs(float((b - a)[0] * ac[1] - (b - a)[1] * ac[0])) / length
            if off <= tol and 0.0 < float((b - a) @ ac) < length * length:
                keep[idx[k]] = False
                changed = True
    return q[keep]


def canonical(ring, digits=3):
    """Start-independent, orientation-independent form of one closed ring.

    Reversing the loop has to keep the same first vertex: ``q[::-1]`` starts the
    reversed cycle at the vertex *before* the minimum, so the same ring stored in
    the opposite direction never reached the same form and a correct match could
    read as a miss.  Rolling the reversal by one puts it back on ``q[0]``.
    """
    q = np.round(np.asarray(ring, dtype=float), digits)
    if len(q) > 1 and np.allclose(q[0], q[-1]):
        q = q[:-1]
    start = int(np.lexsort((q[:, 1], q[:, 0]))[0])
    q = np.roll(q, -start, axis=0)
    forward = tuple(map(tuple, q))
    backward = tuple(map(tuple, np.roll(q[::-1], 1, axis=0)))
    return min(forward, backward)


def ring_edges(ring, digits=3):
    """The ring as a sorted multiset of undirected edges.

    An independent answer to "same ring": it assumes nothing about the starting
    vertex or the direction of travel, so it can be used to check ``canonical``
    instead of trusting it.
    """
    q = np.round(np.asarray(ring, dtype=float), digits)
    if len(q) > 1 and np.allclose(q[0], q[-1]):
        q = q[:-1]
    pairs = []
    for i in range(len(q)):
        a, b = tuple(q[i]), tuple(q[(i + 1) % len(q)])
        pairs.append((a, b) if a <= b else (b, a))
    return tuple(sorted(pairs))


def compare(ours_path, ref_path, ours_scale, levels):
    for level in levels:
        ours = plane_rings(ours_path, ours_scale, level)
        ref = plane_rings(ref_path, 1.0, level)
        mine = {canonical(simplify(r)) for r in ours}
        theirs = {canonical(simplify(r)) for r in ref}
        shared = mine & theirs
        print("level %.3f  ours %d rings, ref %d rings, identical %d (%.0f%% of ref)"
              % (level, len(ours), len(ref), len(shared),
                 100.0 * len(shared) / max(len(ref), 1)))
        only_ref = [r for r in (canonical(simplify(x)) for x in ref) if r not in mine]
        only_ours = [r for r in (canonical(simplify(x)) for x in mine) if r not in theirs]
        if only_ref:
            print("   ref-only %d, e.g." % len(only_ref))
            for r in only_ref[:3]:
                print("     n=%d  %s" % (len(r), [(round(p[0], 2), round(p[1], 2)) for p in r[:6]]))
        if only_ours:
            print("   ours-only %d, e.g." % len(only_ours))
            for r in only_ours[:3]:
                print("     n=%d  %s" % (len(r), [(round(p[0], 2), round(p[1], 2)) for p in r[:6]]))


if __name__ == "__main__":
    ours = sys.argv[1]
    ref = sys.argv[2]
    scale = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
    levels = [float(x) for x in sys.argv[4:]] or [626.344, 639.044]
    compare(ours, ref, scale, levels)

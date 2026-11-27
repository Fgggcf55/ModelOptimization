"""Whole-part wire comparison: every polygon edge of ours against MoI's.

The planar probe only covers one face.  This one walks all polygons, splits each
segment at any vertex that lies on it, and reports the length of what each side
has that the other does not.
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from wire_diff import read, weld  # noqa: E402


def segments(verts, faces):
    out = []
    for face in faces:
        ring = list(face)
        for a, b in zip(ring, ring[1:] + ring[:1]):
            out.append([verts[a], verts[b]])
    return np.asarray(out, dtype=float)


def node(segs, vertices, tol=1e-3):
    out = []
    for a, b in segs:
        d = b - a
        length = float(np.linalg.norm(d))
        if length < 1e-9:
            continue
        u = d / length
        rel = vertices - a
        along = rel @ u
        perp = np.linalg.norm(rel - np.outer(along, u), axis=1)
        mask = (perp < tol) & (along > tol) & (along < length - tol)
        cuts = np.sort(along[mask])
        if len(cuts):
            keep = np.concatenate(([True], np.diff(cuts) > tol))
            cuts = cuts[keep]
        points = [a] + [a + u * t for t in cuts] + [b]
        for p, q in zip(points, points[1:]):
            out.append([p, q])
    return np.asarray(out, dtype=float)


def covered(seg, centres, dirs, halves, tol=2e-3):
    a, b = seg
    d = b - a
    length = float(np.linalg.norm(d))
    if length < 1e-9:
        return True
    u = d / length
    mid = 0.5 * (a + b)
    align = np.abs(dirs @ u) > 1.0 - 1e-6
    if not align.any():
        return False
    idx = np.flatnonzero(align)
    rel = mid - centres[idx]
    across = np.linalg.norm(rel - np.outer(rel @ u, u), axis=1)
    inside = np.abs(rel @ u) <= halves[idx] + tol
    return bool(np.any((across < tol) & inside))


def describe(segs, other, label):
    d = segs[:, 1] - segs[:, 0]
    length = np.linalg.norm(d, axis=1)
    ok = length > 1e-9
    segs, d, length = segs[ok], d[ok], length[ok]
    pool_dirs = (other[:, 1] - other[:, 0]) / np.maximum(
        np.linalg.norm(other[:, 1] - other[:, 0], axis=1)[:, None], 1e-30
    )
    pool_centres = 0.5 * (other[:, 0] + other[:, 1])
    pool_halves = 0.5 * np.linalg.norm(other[:, 1] - other[:, 0], axis=1)
    missing = []
    loose = []
    for seg in segs:
        if not covered(seg, pool_centres, pool_dirs, pool_halves):
            size = float(np.linalg.norm(seg[1] - seg[0]))
            missing.append(size)
            loose.append((size, seg))
    loose.sort(key=lambda r: -r[0])
    buckets = {}
    for size, seg in loose:
        key = round(float(0.5 * (seg[0][1] + seg[1][1])), 1)
        buckets[key] = buckets.get(key, 0.0) + size
    top = sorted(buckets.items(), key=lambda kv: -kv[1])[:6]
    print("     by y:", [(k, round(v, 1)) for k, v in top])
    for size, seg in loose[:6]:
        print(
            "     %8.3f  (%9.3f,%9.3f,%9.3f) -> (%9.3f,%9.3f,%9.3f)"
            % (size, *seg[0], *seg[1])
        )
    total = float(length.sum())
    missing = float(np.sum(missing))
    print(
        "  %-6s segments %5d  length %9.1f mm  unmatched %9.1f mm (%.2f%%)"
        % (label, len(segs), total, missing, 100.0 * missing / max(total, 1e-9))
    )
    return missing


def main():
    ours_path, ref_path = sys.argv[1], sys.argv[2]
    scale = 1000.0
    v, f = read(ours_path)
    v = v * scale
    # The FBX exporter writes Y-up; MoI writes the CAD frame.
    v = v[:, [0, 2, 1]] * np.array([1.0, 1.0, -1.0])
    ours_v, ours_f = weld(v, f)
    v, f = read(ref_path)
    moi_v, moi_f = weld(v, f)
    # The two exports may sit in different places; the part is identical, so line
    # them up by the bounding box before comparing wiring.
    shift = moi_v.min(axis=0) - ours_v.min(axis=0)
    if float(np.abs(shift).max()) > 1e-3:
        print("shift %s" % np.round(shift, 3).tolist())
        ours_v = ours_v + shift
    ours = segments(ours_v, ours_f)
    ref = segments(moi_v, moi_f)
    vertices = np.unique(np.round(np.vstack([ours.reshape(-1, 3), ref.reshape(-1, 3)]), 4), axis=0)
    ours = node(ours, vertices)
    ref = node(ref, vertices)
    print("ours %d segs / MoI %d segs" % (len(ours), len(ref)))
    describe(ours, ref, "ours")
    describe(ref, ours, "MoI")


if __name__ == "__main__":
    main()

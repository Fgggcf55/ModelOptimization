"""Measure how far our planar wiring is from MoI, segment by segment.

Both models are projected onto the same planar face and their polygon edges are
compared as geometric segments.  A segment counts as matching when the other
model has the same segment, or a longer one that covers it.  What is left over
is exactly the wiring difference, reported as length so progress is numeric.
"""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[2] / 'app'))

from fbx_tools import FBX  # noqa: E402


def read(path):
    p = Path(path)
    if p.suffix.lower() == '.obj':
        verts, faces = [], []
        for line in open(p, encoding='utf-8', errors='ignore'):
            if line.startswith('v '):
                verts.append([float(x) for x in line.split()[1:4]])
            elif line.startswith('f '):
                faces.append([int(t.split('/')[0]) - 1 for t in line.split()[1:]])
        return np.asarray(verts, dtype=float), faces
    f = FBX(p)
    verts, faces, base = [], [], 0
    for geo, polys in zip(f.geometry(), f.polygons()):
        v = np.asarray(geo.first('Vertices').props[0], dtype=float).reshape(-1, 3)
        verts.append(v)
        faces.extend([[base + int(i) for i in poly] for poly in polys])
        base += len(v)
    return np.vstack(verts), faces


def weld(verts, faces, tol=4):
    keys = {}
    remap = []
    for p in verts:
        key = tuple(np.round(p, tol))
        if key not in keys:
            keys[key] = len(keys)
        remap.append(keys[key])
    remap = np.asarray(remap)
    out = []
    for face in faces:
        ring = []
        for index in face:
            index = int(remap[index])
            if not ring or ring[-1] != index:
                ring.append(index)
        if len(ring) > 1 and ring[0] == ring[-1]:
            ring.pop()
        if len(ring) >= 3:
            out.append(ring)
    return np.array(list(keys.keys())), out


def plane_segments(verts, faces, axis, level, flip_v=False):
    """Edges of the faces that sit on the given plane, in 2D (u, v)."""
    other = [i for i in range(3) if i != axis]
    segs = []
    points = []
    keep = 0
    for face in faces:
        pts = verts[face]
        n = np.cross(pts, np.roll(pts, -1, axis=0)).sum(axis=0)
        norm = np.linalg.norm(n)
        if norm == 0:
            continue
        n = n / norm
        if abs(n[axis]) < 0.95:
            continue
        if abs(pts[:, axis].mean() - level) > 0.05:
            continue
        keep += 1
        uv = pts[:, other]
        if flip_v:
            uv[:, 1] *= -1
        points.append(uv)
        for i in range(len(uv)):
            segs.append([uv[i], uv[(i + 1) % len(uv)]])
    centre = np.vstack(points).mean(axis=0) if points else np.zeros(2)
    return np.asarray(segs, dtype=float), keep, centre


def quantise(seg, digits=3):
    a = tuple(np.round(seg[0], digits))
    b = tuple(np.round(seg[1], digits))
    return (a, b) if a <= b else (b, a)


def covered(seg, pool):
    """True when some segment in pool lies on the same line and covers seg."""
    a, b = seg
    d = b - a
    length = np.linalg.norm(d)
    if length < 1e-9:
        return True
    d = d / length
    for other in pool:
        e = other[1] - other[0]
        el = np.linalg.norm(e)
        if el < 1e-9:
            continue
        e = e / el
        if abs(abs(np.dot(d, e)) - 1.0) > 1e-6:
            continue
        if abs(np.cross(e, a - other[0])) > 2e-3:
            continue
        ta = np.dot(a - other[0], e)
        tb = np.dot(b - other[0], e)
        if min(ta, tb) > -1e-6 and max(ta, tb) < el + 1e-6:
            return True
    return False


def node_segments(segs, vertices):
    """Split every segment at any vertex that lies on it.

    MoI breaks a long outline into 6 mm pieces while we may emit it whole, so
    comparing raw segments would report both sides as wrong.  Sharing one
    vertex set levels the two before the comparison.
    """
    out = []
    for seg in segs:
        a, b = seg
        d = b - a
        length = float(np.linalg.norm(d))
        if length < 1e-9:
            continue
        u = d / length
        rel = vertices - a
        along = rel @ u
        across = np.abs(rel[:, 0] * u[1] - rel[:, 1] * u[0])
        mask = (across < 1.5e-3) & (along > 1e-3) & (along < length - 1e-3)
        cuts = np.sort(along[mask])
        cuts = cuts[np.concatenate(([True], np.diff(cuts) > 1e-3))] if len(cuts) else cuts
        points = [a] + [a + u * t for t in cuts] + [b]
        for p, q in zip(points, points[1:]):
            out.append([p, q])
    return np.asarray(out, dtype=float)


def diff(ours, theirs, label):
    """ours/theirs: (N,2,2) segments. Reports what each side has alone."""
    ours = np.asarray(ours, dtype=float).reshape(-1, 2, 2)
    theirs = np.asarray(theirs, dtype=float).reshape(-1, 2, 2)
    vertices = np.vstack([ours.reshape(-1, 2), theirs.reshape(-1, 2)])
    vertices = np.unique(np.round(vertices, 4), axis=0)
    ours = node_segments(ours, vertices)
    theirs = node_segments(theirs, vertices)

    def bucket(segs):
        out = {}
        for seg in segs:
            out.setdefault(quantise(seg), seg)
        return out

    left, right = bucket(ours), bucket(theirs)
    shared = set(left) & set(right)
    only_left = [(float(np.linalg.norm(left[k][1] - left[k][0])), left[k]) for k in set(left) - shared]
    only_right = [(float(np.linalg.norm(right[k][1] - right[k][0])), right[k]) for k in set(right) - shared]
    only_left.sort(key=lambda r: -r[0])
    only_right.sort(key=lambda r: -r[0])

    len_ours = sum(float(np.linalg.norm(s[1] - s[0])) for s in left.values())
    len_moi = sum(float(np.linalg.norm(s[1] - s[0])) for s in right.values())
    len_only_ours = sum(length for length, _ in only_left)
    len_only_moi = sum(length for length, _ in only_right)
    overlap = 200.0 * (len_ours - len_only_ours) / max(1e-9, len_ours + len_moi)

    print(f"== {label}")
    print(f"  segments  ours {len(left)}  moi {len(right)}   shared {len(shared)}")
    print(f"  length    ours {len_ours:.1f} mm  moi {len_moi:.1f} mm")
    print(f"  ours-only {len(only_left)} segs / {len_only_ours:.1f} mm")
    for length, s in only_left[:5]:
        print(f"     {length:7.3f}  ({s[0][0]:8.3f},{s[0][1]:8.3f}) -> ({s[1][0]:8.3f},{s[1][1]:8.3f})")
    print(f"  moi-only  {len(only_right)} segs / {len_only_moi:.1f} mm")
    for length, s in only_right[:5]:
        print(f"     {length:7.3f}  ({s[0][0]:8.3f},{s[0][1]:8.3f}) -> ({s[1][0]:8.3f},{s[1][1]:8.3f})")
    print(f"  line overlap {overlap:.1f}%")
    return only_left, only_right


def main():
    ours_path, moi_path = sys.argv[1], sys.argv[2]
    axis = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    flip = '--flip' in sys.argv

    ours_v, ours_f = read(ours_path)
    if np.ptp(ours_v[:, axis]) < 50:  # our FBX is in metres
        ours_v = ours_v * 1000.0
    if '--swap-yz' in sys.argv:
        # The FBX exporter writes Y-up; MoI writes the CAD frame.
        ours_v = ours_v[:, [0, 2, 1]] * np.array([1.0, 1.0, -1.0])
    moi_v, moi_f = read(moi_path)
    ours_v, ours_f = weld(ours_v, ours_f)
    moi_v, moi_f = weld(moi_v, moi_f)

    def pick(verts, faces, axis):
        """Planar layer along the axis that carries the most area."""
        totals = {}
        for face in faces:
            pts = verts[face]
            n = np.cross(pts, np.roll(pts, -1, axis=0)).sum(axis=0)
            norm = np.linalg.norm(n)
            if norm == 0 or abs(n[axis] / norm) < 0.95:
                continue
            level = round(float(pts[:, axis].mean()), 3)
            totals[level] = totals.get(level, 0.0) + norm / 2
        return totals

    ours_totals = pick(ours_v, ours_f, axis)
    moi_totals = pick(moi_v, moi_f, axis)
    moi_level = max(moi_totals, key=lambda k: (moi_totals[k], -k))
    moi_area = moi_totals[moi_level]
    # Our export may sit elsewhere in space, so take the layer with a matching
    # area, preferring the one nearest MoI's level (it picks the right side).
    same = [k for k, a in ours_totals.items() if abs(a - moi_area) < 0.05 * moi_area]
    ours_level = min(same or ours_totals, key=lambda k: abs(k - moi_level))
    ours_area = ours_totals[ours_level]
    print(
        "largest layer  ours %.3f (%.1f mm2)   moi %.3f (%.1f mm2)"
        % (ours_level, ours_area, moi_level, moi_area)
    )
    ours_segs, ours_n, ours_c = plane_segments(ours_v, ours_f, axis, ours_level, False)
    moi_segs, moi_n, moi_c = plane_segments(moi_v, moi_f, axis, moi_level, False)
    print(f"plane axis {axis}   faces ours {ours_n} moi {moi_n}")
    # Two exports of the same part may sit in different places; wiring is what we
    # compare, so line the layers up by their centroid first.
    shift = moi_c - ours_c
    if float(np.linalg.norm(shift)) < 2.0:
        # Same frame: the layer centroids differ a little only because the sets of
        # vertices differ, so a shift would spoil the comparison.
        shift = np.zeros(2)
    ours_segs = ours_segs + shift
    print("centre shift %.3f, %.3f" % (shift[0], shift[1]))
    if flip:
        ours_segs[:, :, 1] *= -1
    diff(ours_segs, moi_segs, f"{Path(ours_path).name} vs {Path(moi_path).name}")


if __name__ == "__main__":
    main()

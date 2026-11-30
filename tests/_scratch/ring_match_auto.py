"""Ring comparison for any part, without hand-entered axes or levels.

``ring_match.py`` requires the axis and the layer height as arguments, and both
were written for one particular plate (Y-up, level 626.344).  Every other part
needed a script edit, which makes "all parts at 100%" impossible to check.  This
version finds the layers itself: it buckets planar faces by the dominant normal
axis and the height along it, ranks the buckets by area, and compares the rings
of the three largest.

    ring_match_auto.py <ours.fbx> <ref.obj> [scale]

The export pipeline writes metres with Z up while the MoI reference is
millimetres with Y up, so the same axis swap and scale as ``ring_match.py`` is
applied to our side before anything is measured.
"""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from ring_match import canonical, plane_rings, simplify  # noqa: E402
from wire_diff import read, weld  # noqa: E402


def planar_layers(verts, faces, limit=3):
    """Largest planar layers as ``(axis, level, area)``, biggest first."""
    buckets = {}
    for face in faces:
        pts = verts[list(face)]
        nxt = np.roll(pts, -1, axis=0)
        normal = np.cross(pts - pts.mean(0), nxt - pts.mean(0)).sum(axis=0)
        norm = np.linalg.norm(normal)
        if norm <= 1e-12:
            continue
        unit = normal / norm
        axis = int(np.abs(unit).argmax())
        if abs(unit[axis]) < 0.98:
            continue
        level = float(np.round(pts[:, axis].mean(), 2))
        key = (axis, level)
        buckets[key] = buckets.get(key, 0.0) + 0.5 * norm
    ranked = sorted(buckets.items(), key=lambda kv: -kv[1])
    return [(key[0], key[1], area) for key, area in ranked[:limit]]


def rings_at(verts, faces, axis, level, tol=0.05):
    out = []
    for face in faces:
        pts = verts[list(face)]
        if abs(float(pts[:, axis].mean()) - level) > tol:
            continue
        nxt = np.roll(pts, -1, axis=0)
        normal = np.cross(pts - pts.mean(0), nxt - pts.mean(0)).sum(axis=0)
        norm = np.linalg.norm(normal)
        if norm <= 1e-12 or abs(normal[axis] / norm) < 0.98:
            continue
        keep = [a for a in range(3) if a != axis]
        out.append(pts[:, keep])
    return out


def load_ours(path, scale):
    """Our export in reference coordinates: metres to millimetres, Z-up to Y-up."""
    verts, faces = read(path)
    verts = np.asarray(verts, dtype=float) * scale
    return weld(verts[:, [0, 2, 1]] * np.array([1.0, 1.0, -1.0]), faces)


def write_obj(path, verts, faces):
    with open(path, "w", encoding="utf-8") as handle:
        for point in np.asarray(verts, dtype=float):
            handle.write("v %.6f %.6f %.6f\n" % (point[0], point[1], point[2]))
        for face in faces:
            handle.write("f " + " ".join(str(int(i) + 1) for i in face) + "\n")


def main():
    ours, ref = sys.argv[1], sys.argv[2]
    scale = float(sys.argv[3]) if len(sys.argv) > 3 else 1000.0
    ref_verts, ref_faces = weld(*read(ref))
    verts, faces = load_ours(ours, scale)
    shift = ref_verts.min(axis=0) - verts.min(axis=0)
    verts = verts + shift
    print("shift %s mm   size ours %s  ref %s"
          % (np.round(shift, 2).tolist(), np.round(np.ptp(verts, axis=0), 2).tolist(),
             np.round(np.ptp(ref_verts, axis=0), 2).tolist()))
    aligned = Path(ours).with_name("_aligned.obj")
    write_obj(aligned, verts, faces)
    ours = str(aligned)
    ours_faces = faces
    print("ours %d faces, ref %d faces" % (len(ours_faces), len(ref_faces)))
    layers = planar_layers(ref_verts, ref_faces, 3)
    ours_layers = planar_layers(verts, faces, 512)
    total_ref = total_hit = 0
    for axis, level, area in layers:
        # Our faces sit on the exact CAD surface while the reference is an
        # inscribed tessellation, so the same plane can be a few hundredths of a
        # millimetre apart — a hard 0.05 window then drops the whole layer and
        # reports "ours 0" for a layer that is there.  Pair the two layers by
        # nearest height, print the offset, and sample each at its own level.
        gap, near = min(
            ((abs(l - level), l) for a, l, _ in ours_layers if a == axis),
            default=(float("inf"), level),
        )
        at = near if gap <= 0.5 else level
        mine = {canonical(simplify(r)) for r in plane_rings(ours, 1.0, at, axis)}
        theirs = {canonical(simplify(r)) for r in plane_rings(ref, 1.0, level, axis)}
        shared = len(mine & theirs)
        total_ref += len(theirs)
        total_hit += shared
        print(
            "axis %d level %10.3f  area %9.0f  ours %3d  ref %3d  identical %3d (%.0f%%)%s"
            % (axis, level, area, len(mine), len(theirs), shared,
               100.0 * shared / max(len(theirs), 1),
               "" if abs(at - level) < 1e-9 else "  offset %+.3f" % (at - level))
        )
    if total_ref:
        print("total %d/%d (%.0f%%)" % (total_hit, total_ref, 100.0 * total_hit / total_ref))


if __name__ == '__main__':
    main()

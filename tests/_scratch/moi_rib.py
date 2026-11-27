"""Dissect the partition lines MoI puts on one planar surface.

Internal lines (shared by two faces) are the wiring; boundary lines are the
opening outlines.  Printing them with their relation to the openings tells us
exactly where MoI connects two holes.
"""

import collections
import sys

import numpy as np

def load_obj(path):
    verts = []
    faces = []
    with open(path, 'r', encoding='utf-8', errors='ignore') as handle:
        for line in handle:
            if line.startswith('v '):
                verts.append([float(v) for v in line.split()[1:4]])
            elif line.startswith('f '):
                faces.append([int(t.split('/')[0]) - 1 for t in line.split()[1:]])
    return np.array(verts, dtype=np.float64), faces


def choose_plane(pos, faces, wanted=None):
    groups = collections.defaultdict(list)
    for index, face in enumerate(faces):
        ring = pos[face]
        normal = np.cross(ring[1] - ring[0], ring[2] - ring[0])
        area = np.linalg.norm(normal) * 0.5
        if area <= 1e-9:
            continue
        normal = normal / (2 * area)
        key = tuple(np.round(normal, 1))
        groups[key].append((index, area, float(np.dot(normal, ring.mean(0)))))
    if len(sys.argv) > 2:
        key = tuple(float(t) for t in sys.argv[2].split(','))
        return key, groups[key]
    for key, rows in sorted(groups.items(), key=lambda kv: -sum(a for _, a, _ in kv[1]))[:6]:
        print("  candidate %s  faces=%d  area=%.1f" % (key, len(rows), sum(a for _, a, _ in rows)))
    best = max(groups.items(), key=lambda kv: sum(a for _, a, _ in kv[1]))
    return best[0], best[1]


def plane_basis(pos, faces, key):
    normal = np.array(key, dtype=float)
    normal /= np.linalg.norm(normal)
    seed = np.array([0.0, 0.0, 1.0])
    if abs(np.dot(seed, normal)) > 0.9:
        seed = np.array([1.0, 0.0, 0.0])
    u = np.cross(normal, seed)
    u /= np.linalg.norm(u)
    v = np.cross(normal, u)
    return u, v, normal


def weld(pos, faces, tol=4):
    keys = {}
    remap = []
    for p in pos:
        key = tuple(np.round(p, tol))
        if key not in keys:
            keys[key] = len(keys)
        remap.append(keys[key])
    remap = np.array(remap)
    out = []
    for face in faces:
        ring = []
        for index in face:
            index = int(remap[index])
            if not ring or ring[-1] != index:
                ring.append(index)
        if len(ring) > 1 and ring[0] == ring[-1]:
            ring.pop()
        out.append(ring)
    return np.array(list(keys.keys())), out


def main():
    path = sys.argv[1]
    raw_pos, raw_faces = load_obj(path)
    pos, faces = weld(raw_pos, raw_faces)
    print(f"welded verts {len(pos)} (raw {len(raw_pos)})  faces {len(faces)}")
    key, members = choose_plane(pos, faces, None)
    print(f"plane normal {key}  faces {len(members)}")
    u, v, n = plane_basis(pos, faces, key)
    origin = pos[faces[members[0][0]]].mean(0)

    def uv(p):
        d = np.asarray(p, dtype=float) - origin
        return np.array([np.dot(d, u), np.dot(d, v)])

    # Classify every edge of this plane's faces.
    use = collections.Counter()
    owner = collections.defaultdict(list)
    for index, _, _ in members:
        ring = faces[index]
        for a, b in zip(ring, ring[1:] + ring[:1]):
            edge = (min(a, b), max(a, b))
            use[edge] += 1
            owner[edge].append(index)

    boundary = [e for e, c in use.items() if c == 1]
    internal = [e for e, c in use.items() if c == 2]
    print(f"edges boundary={len(boundary)} internal={len(internal)}")

    # Openings: connected boundary chains that are small closed loops.
    adj = collections.defaultdict(list)
    for a, b in boundary:
        adj[a].append(b)
        adj[b].append(a)
    seen = set()
    loops = []
    for start in adj:
        if start in seen:
            continue
        stack = [start]
        comp = []
        while stack:
            node = stack.pop()
            if node in seen:
                continue
            seen.add(node)
            comp.append(node)
            stack.extend(adj[node])
        if len(comp) <= 8:
            loops.append(comp)
    print(f"closed loops (<=8 pts) = {len(loops)}")

    outlines = []
    for comp in loops:
        pts = np.array([uv(pos[i]) for i in comp])
        if len(comps := comp) >= 3:
            hull_area = 0.5 * abs(
                np.dot(pts[:, 0], np.roll(pts[:, 1], -1))
                - np.dot(pts[:, 1], np.roll(pts[:, 0], -1))
            )
            outlines.append((comp, pts, hull_area))
    areas = sorted(a for _, _, a in outlines)
    if areas:
        print("loop areas: min %.2f  median %.2f  max %.2f" % (areas[0], areas[len(areas) // 2], areas[-1]))

    small = [o for o in outlines if o[2] < 0.35 * areas[-1]] if areas else []

    def nearest_hole(p):
        best = (1e18, -1, -1.0)
        for index, (_, pts, _) in enumerate(small):
            distances = np.linalg.norm(pts - p, axis=1)
            k = int(np.argmin(distances))
            if distances[k] < best[0]:
                best = (float(distances[k]), index, float(k))
        return best

    rows = []
    for a, b in internal:
        pa, pb = uv(pos[a]), uv(pos[b])
        length = float(np.linalg.norm(pa - pb))
        da, ha, _ = nearest_hole(pa)
        db, hb, _ = nearest_hole(pb)
        rows.append((length, a, b, pa, pb, da, ha, db, hb))
    rows.sort(key=lambda r: r[0])
    print("\nshortest internal lines (the connectors):")
    print("  len     A                 B                distA holeA  distB holeB")
    for length, a, b, pa, pb, da, ha, db, hb in rows[:18]:
        print(
            "  %6.3f  (%7.3f,%7.3f) (%7.3f,%7.3f)  %6.3f %4d  %6.3f %4d"
            % (length, pa[0], pa[1], pb[0], pb[1], da, ha, db, hb)
        )

    print("\nlongest internal lines:")
    for length, a, b, pa, pb, da, ha, db, hb in rows[-8:]:
        print(
            "  %6.3f  (%7.3f,%7.3f) (%7.3f,%7.3f)  %6.3f %4d  %6.3f %4d"
            % (length, pa[0], pa[1], pb[0], pb[1], da, ha, db, hb)
        )


if __name__ == "__main__":
    main()

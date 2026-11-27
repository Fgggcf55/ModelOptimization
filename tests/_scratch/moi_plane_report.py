"""Report the face partition of the largest flat plane in a MoI OBJ export."""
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


def main():
    path = sys.argv[1]
    pos, faces = load_obj(path)
    print('verts', len(pos), 'faces', len(faces))

    # Newell normal + area for every face
    info = []
    for face in faces:
        ring = pos[face]
        nxt = np.roll(ring, -1, axis=0)
        normal = np.array([
            np.sum((ring[:, 1] - nxt[:, 1]) * (ring[:, 2] + nxt[:, 2])),
            np.sum((ring[:, 2] - nxt[:, 2]) * (ring[:, 0] + nxt[:, 0])),
            np.sum((ring[:, 0] - nxt[:, 0]) * (ring[:, 1] + nxt[:, 1])),
        ])
        area = np.linalg.norm(normal) * 0.5
        info.append((normal / (2 * area + 1e-12), area))

    normals = np.array([i[0] for i in info])
    areas = np.array([i[1] for i in info])

    # Bucket by quantised normal direction
    key = np.round(normals, 2)
    buckets = collections.defaultdict(lambda: [0, 0.0])
    for k, a in zip(map(tuple, key), areas):
        buckets[k][0] += 1
        buckets[k][1] += a
    ranked = sorted(buckets.items(), key=lambda kv: -kv[1][1])[:6]
    print('\nnormal bucket      faces      area')
    for k, (count, area) in ranked:
        print('  %-18s %5d %10.1f' % (k, count, area))

    best = ranked[0][0]
    mask = np.all(key == np.array(best), axis=1)
    subset = [faces[i] for i in np.nonzero(mask)[0]]
    sizes = np.array([len(f) for f in subset])
    print('\n--- plane %s : %d faces' % (best, len(subset)))
    print('vertex-count histogram', dict(sorted(collections.Counter(sizes.tolist()).items())))
    print('total area %.1f' % areas[mask].sum())

    # Convert to 2-D and dump polygon rings of the middle of the plate
    axis = int(np.argmax(np.abs(np.array(best))))
    uv = [a for a in range(3) if a != axis]
    flat = pos[:, uv]
    lo, hi = flat[flat[:, 0].argsort()][len(flat) // 2 - 1]
    by_centre = []
    for f in subset:
        c = flat[f].mean(axis=0)
        by_centre.append((c, f))
    by_centre.sort(key=lambda cf: (round(cf[0][1], 3), cf[0][0]))

    print('\nfirst 24 polygons (centre u,v -> ring size / vertices):')
    for centre, f in by_centre[:24]:
        ring = flat[f]
        print('  (%7.3f,%7.3f) n=%2d  %s' % (
            centre[0], centre[1], len(f),
            ' '.join('(%.2f,%.2f)' % (p[0], p[1]) for p in ring[:12])))


if __name__ == '__main__':
    main()

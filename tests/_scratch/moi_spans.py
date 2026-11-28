"""Spans of the paving lines in one MoI planar layer.

Prints, per X line and per Z line, the stretches where the export actually draws
it.  The paving rule is "a line exists only where it separates openings", and
this is the ground truth for that rule.
"""
import collections
import sys

import numpy as np


def load(path):
    verts, faces = [], []
    with open(path, encoding='utf-8', errors='ignore') as handle:
        for line in handle:
            if line.startswith('v '):
                verts.append([float(v) for v in line.split()[1:4]])
            elif line.startswith('f '):
                faces.append([int(t.split('/')[0]) - 1 for t in line.split()[1:]])
    return np.array(verts, dtype=float), faces


def main():
    path = sys.argv[1]
    level = float(sys.argv[2]) if len(sys.argv) > 2 else 626.344
    verts, faces = load(path)
    segs = collections.Counter()
    for face in faces:
        pts = verts[face]
        if abs(float(pts[:, 1].mean()) - level) > 0.05:
            continue
        ring = pts[:, [0, 2]]
        for a, b in zip(ring, np.roll(ring, -1, axis=0)):
            if abs(a[0] - b[0]) < 1e-6:
                segs[('V', round(float(a[0]), 2), round(float(min(a[1], b[1])), 2),
                      round(float(max(a[1], b[1])), 2))] += 1
            elif abs(a[1] - b[1]) < 1e-6:
                segs[('H', round(float(a[1]), 2), round(float(min(a[0], b[0])), 2),
                      round(float(max(a[0], b[0])), 2))] += 1
    for key in ('V', 'H'):
        values = sorted({k[1] for k in segs if k[0] == key})
        print('%s lines: %d  %s' % (key, len(values), values))
        for value in values:
            spans = sorted((k[2], k[3]) for k in segs if k[0] == key and k[1] == value)
            print('  %8.2f n=%-3d %s' % (value, len(spans), spans))


main()

import sys
import numpy as np

path = sys.argv[1]
verts = []
faces = []
with open(path, 'r', encoding='utf-8', errors='ignore') as fh:
    for line in fh:
        if line.startswith('v '):
            verts.append([float(x) for x in line.split()[1:4]])
        elif line.startswith('f '):
            faces.append([int(t.split('/')[0]) for t in line.split()[1:]])
widths = np.array([len(f) for f in faces])
print('file', path)
print('vertices', len(verts), 'faces', len(faces))
print('quads', int((widths == 4).sum()), 'tris', int((widths == 3).sum()),
      'ngons', int((widths > 4).sum()), 'max_sides', int(widths.max()))
if (widths > 4).any():
    vals, cnt = np.unique(widths[widths > 4], return_counts=True)
    print('ngon histogram', list(zip(vals.tolist(), cnt.tolist())))

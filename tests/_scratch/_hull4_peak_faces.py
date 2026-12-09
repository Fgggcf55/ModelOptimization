"""Find every imported triangle above a frozen nearest-surface distance."""
import numpy as np
from _hull4_triangle_grade import gap
from _r196_trim_grid import faces
from _r220_strip_score import tessellation


def locate_peaks(path, rings, owners, threshold):
    tri, polys = tessellation(path, rings)
    probes = np.concatenate([tri.mean(1, keepdims=True), (tri + np.roll(tri,-1,axis=1))*.5], axis=1)
    # A distance to the owning analytic surface bounds the nearest of all surfaces.
    # Filter by that bound before applying the exact frozen all-surface measurement.
    results = []
    for owner in np.unique(owners):
        indices = np.flatnonzero(owners[polys] == owner)
        flat = probes[indices].reshape(-1, 3)
        unique, inverse = np.unique(flat, axis=0, return_inverse=True)
        near = gap(faces[owner][0], unique)
        for other, (surface, *_) in enumerate(faces):
            active = near > threshold
            if not active.any():
                break
            if other != owner:
                near[active] = np.minimum(near[active], gap(surface, unique[active]))
        values = near[inverse].reshape(-1, 4)
        for j in np.flatnonzero(values.max(axis=1) > threshold):
            i = indices[j]
            spot = np.argmax(values[j])
            results.append((values[j,spot], int(owner)+1, int(polys[i]), int(i), int(spot)))
    results.sort(reverse=True)
    for peak, face, poly, i, spot in results:
        print(f"{path.stem} above {threshold:.4f} mm: face {face}, polygon {poly} ({len(rings[poly])} sides), "
              f"triangle {i}, probe {spot}, nearest surface {peak:.6f} mm")
    return results

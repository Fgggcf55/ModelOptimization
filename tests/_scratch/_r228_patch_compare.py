"""Compare both FBX read-backs and the MoI OBJ on each affected CAD patch."""
import numpy as np
from matplotlib import pyplot as plt
from matplotlib.collections import LineCollection
from shapely.geometry import Point, Polygon

import _r196_trim_grid as grid
from _r200_hull4_compare import read_back
from _r220_strip_score import tessellation, sample_distances
from _r223_moi_deviation import moi_mesh


def patch_compare(prior, path, owners, targets, output, *, after_owners=None):
    if after_owners is None:
        after_owners = owners
    before, after = read_back(prior), read_back(path)
    geometry = []
    for file, rings, groups in ((prior, before, owners), (path, after, after_owners)):
        triangles, indices = tessellation(file, rings)
        geometry.append((file.stem, triangles, groups[indices]))
    triangles, labels = moi_mesh()
    geometry.append(("MoI OBJ", triangles, labels))
    fig, axes = plt.subplots(len(targets), 2, squeeze=False, figsize=(9, 2.75 * len(targets)),
                             layout="constrained")
    for panels, (face, index) in zip(axes, targets, strict=True):
        surface, bounds, *_ = grid.faces[face-1]
        uv, = grid.C._surface_uv(surface, bounds, [before[index]])
        patch = Polygon(uv)
        assert patch.is_valid and patch.area > 0
        u0, v0, u1, v1 = patch.bounds
        ticks = (np.arange(21) + .5) / 21
        coords = [(u,v) for v in v0 + ticks * (v1-v0) for u in u0 + ticks * (u1-u0)]
        keep = np.array([patch.covers(Point(*uv)) for uv in coords])
        probes = [surface.Value(*uv).Coord() for valid, uv in zip(keep, coords, strict=True) if valid]
        fields = []
        for name, tri, faces in geometry:
            dist = sample_distances(tri[faces == face-1], probes)
            field = np.full(len(coords), np.nan)
            field[keep] = dist
            fields.append(field.reshape(21,21))
            print(f"{name}: face {face} polygon {index} footprint, {len(probes)} CAD probes, "
                  f"P95/max {np.percentile(dist,95):.4f}/{max(dist):.4f} mm")
        lines = grid.C._surface_uv(surface, bounds, [r for r,o in zip(after,after_owners,strict=True) if o == face-1])
        for ax, name, field, loops in zip(panels, ("MoI OBJ", "ForgeBridge FBX"),
                                         fields[2:0:-1], (grid.reference(face), lines), strict=True):
            heat = ax.imshow(field, origin="lower", extent=(u0,u1,v0,v1), aspect="auto",
                             interpolation="nearest", cmap="YlOrRd", vmin=0, vmax=np.nanmax(fields[1:]))
            ax.add_collection(LineCollection([np.vstack((r,r[0])) for r in loops], colors="#223140", linewidths=1.2))
            ax.set(xlim=(u0,u1), ylim=(v0,v1), title=f"{name}   /   CAD face {face}   /   region {index}", xlabel="Native U")
        panels[0].set_ylabel("Native V")
        fig.colorbar(heat, ax=list(panels), label="mm")
    fig.suptitle("Hull4   /   Editable wires and CAD-to-mesh distance in the peak regions")
    fig.savefig(output, dpi=180)
    plt.close(fig)

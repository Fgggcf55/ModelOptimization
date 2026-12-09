"""Measure each CAD trim against the boundary of the same actual FBX or MoI patch."""
import argparse
import json
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r200_hull4_compare import ORACLE
from _r220_boundary_strips import edge_uses
from _r230_root_strips import load_prior
from wire_diff import read


def directed(points, segments):
    start = segments[:, 0]
    delta = segments[:, 1] - start
    squared = np.einsum("ij,ij->i", delta, delta)
    keep = squared > 1e-20
    start, delta, squared = start[keep], delta[keep], squared[keep]
    assert len(start) > 0
    worst = 0.
    for i in range(0, len(points), 64):
        relative = points[i:i+64, None] - start
        projection = np.einsum("ijk,jk->ij", relative, delta) / squared
        relative -= np.clip(projection, 0, 1)[:, :, None] * delta
        distance_sq = np.einsum("ijk,ijk->ij", relative, relative)
        worst = max(worst, distance_sq.min(axis=1).max())
    return np.sqrt(worst)


def sample_edges(n):
    samples = {}
    for _, _, _, loops, _ in grid.faces:
        for loop in loops:
            for key, _ in loop:
                if key not in samples:
                    curve = BRepAdaptor_Curve(TopoDS.Edge_s(grid.edges.FindKey(key)))
                    ts = np.linspace(curve.FirstParameter(), curve.LastParameter(), n)
                    samples[key] = np.asarray([curve.Value(t).Coord() for t in ts])
    return samples


def measure(label, xyz, rows, owners, curves, step):
    maxima = []
    for f, (_, _, _, loops, _) in enumerate(grid.faces, 1):
        uses = edge_uses(row for row,o in zip(rows,owners,strict=True) if o+1 == f)
        indices = [(a,b) for a,b in uses if uses[a,b] + uses[b,a] == 1]
        mesh = xyz[np.asarray(indices)]
        probes = []
        for a,b in mesh:
            intervals = max(16, int(np.ceil(np.linalg.norm(b-a)/step)))
            probes.extend(np.linspace(a,b,intervals+1))
        native = [curves[key] for loop in loops for key,_ in loop]
        cad_points = np.concatenate(native)
        cad_segments = np.concatenate([np.stack([line[:-1], line[1:]],axis=1) for line in native])
        cad_to_mesh = directed(cad_points, mesh)
        mesh_to_cad = directed(np.unique(probes,axis=0), cad_segments)
        maxima.append((cad_to_mesh, mesh_to_cad))
    values = np.asarray(maxima)
    for f in (1,5,7,10,24,25):
        print(f"{label} face {f} CAD -> outline / outline -> CAD sampled max mm: "
              f"{values[f-1,0]:.4f} / {values[f-1,1]:.4f}")
    print(f"{label} all {len(values)} faces: {values.max(axis=0).round(4)}, "
          f"peak faces {(values.argmax(axis=0)+1).tolist()}")
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fbx", nargs="+",type=Path)
    parser.add_argument("--moi",action="store_true")
    parser.add_argument("--samples",type=int, default=513)
    parser.add_argument("--step-mm",type=float, default=12.5)
    args = parser.parse_args()
    if args.samples < 3 or args.step_mm <= 0:
        parser.error("Use at least three curve samples and a positive segment step")
    curves = sample_edges(args.samples)
    print(f"{args.samples} samples per native edge, max FBX probe step {args.step_mm} mm")
    if args.moi:
        xyz, rows = read(ORACLE / "hull4_moi.obj")
        owners = np.asarray(json.loads((ORACLE / "moi_owner.json").read_text())["owner"])
        measure("MoI", xyz[:,[0,2,1]]*[1,-1,1], rows, owners, curves, args.step_mm)
    for path in args.fbx:
        measure(path.stem, *load_prior(path), curves, args.step_mm)


if __name__ == "__main__":
    main()

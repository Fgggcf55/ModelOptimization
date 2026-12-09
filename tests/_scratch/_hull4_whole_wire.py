"""Aggregate inner-wire coverage over CAD faces by their normalized UV inner length."""
import json

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool

import _r196_trim_grid as grid
from _r200_hull4_compare import ORACLE
from wire_diff import read


def inner_edges(surface, bounds, rings):
    xyz, inverse = np.unique(np.concatenate(rings), axis=0, return_inverse=True)
    projected, = grid.C._surface_uv(surface, bounds, [xyz])
    loops = np.split(np.asarray(projected)[inverse], np.cumsum(list(map(len, rings)))[:-1])
    return grid.inner_segments(loops, bounds)


def whole_wire(actual, owners, *, details=False):
    xyz, rows = read(ORACLE / "hull4_moi.obj")
    xyz = xyz[:, [0, 2, 1]] * [1, -1, 1]
    ref_owners = json.loads((ORACLE / "moi_owner.json").read_text())["owner"]
    shape = XCAFDoc_ShapeTool.GetShape_s(grid.label)
    faces = list(grid.C._children(shape, TopAbs_FACE, TopoDS.Face_s))
    assert set(owners) == set(ref_owners) == set(range(len(faces)))
    total = np.zeros(2)
    hits = np.zeros(2)
    missed = np.zeros((len(faces), 2))
    for i, face in enumerate(faces):
        bounds = grid.faces[i][1]
        surface = BRepAdaptor_Surface(face)
        ref = [xyz[r] for r, o in zip(rows, ref_owners, strict=True) if o == i]
        mesh = [r for r, o in zip(actual, owners, strict=True) if o == i]
        left, right = [inner_edges(surface, bounds, group) for group in (ref, mesh)]
        fractions = [None, None]
        for k, (source, target) in enumerate(((left, right), (right, left))):
            if len(source):
                length = np.linalg.norm(source[:, 1] - source[:, 0], axis=1).sum()
                total[k] += length
                fractions[k] = grid.covered(source, target) if len(target) else 0.0
                matched = length * fractions[k]
                hits[k] += matched
                missed[i, k] = length - matched
        if details:
            rates = ["—" if f is None else f"{f:.2%}" for f in fractions]
            print(f"| {i+1} | {len(ref)} | {len(mesh)} | {rates[0]} | {rates[1]} |")
    print(f"Whole {len(faces)} CAD faces, normalized UV-length weighted MoI -> FBX {hits[0]/total[0]:.4%}, "
          f"FBX -> MoI {hits[1]/total[1]:.4%}")
    for k, direction in enumerate(("MoI -> FBX", "FBX -> MoI")):
        order = np.argsort(-missed[:, k], kind="stable")[:5]
        print(f"Unmatched share of whole {direction} line length: " +
              ", ".join(f"face {i+1} {missed[i,k]/total[k]:.2%}" for i in order))

if __name__ == "__main__":
    import argparse
    from pathlib import Path
    from _r230_root_strips import load_prior

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fbx", type=Path)
    args = parser.parse_args()
    points, rows, owners = load_prior(args.fbx)
    whole_wire([points[r] for r in rows], owners, details=True)

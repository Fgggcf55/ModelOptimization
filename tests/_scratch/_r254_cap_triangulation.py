"""Check the available Blender loop triangulations of the merged face 26 strips."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r227_strip_loop import choose_start
from _r230_root_strips import export_and_compare, load_prior


def run(prior, output, *, face=26, round_number=254):
    xyz, rows, owners = load_prior(prior)
    after = list(rows)
    selected = np.flatnonzero(owners == face-1)
    for i in selected:
        after[i] = choose_start(face, int(i), rows[i], xyz, prior=prior)
    before = [xyz[r] for r in rows]
    assert edge_uses(after) == edge_uses(rows)
    print("Loop starts changed:", sum(not np.array_equal(rows[i],after[i]) for i in selected))
    export_and_compare(output, prior, round_number, xyz, after, owners, before, owners, {},
                       score_faces=(face, 28 if face==26 else 26, 24, 25), patch_faces=(face,), error_face=face)
    path = output / f"hull4-r{round_number}-ngons.fbx"
    for f in range(1,len(grid.faces)+1):
        assert boundary_incidence(path,owners,f) == boundary_incidence(prior,owners,f), f
    print("Verified unchanged boundary incidence on all 31 CAD faces")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior,args.output)

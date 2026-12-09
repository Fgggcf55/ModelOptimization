"""Measure the rail-7 redistribution with the independent rail-11 insertion held fixed."""
import argparse
from pathlib import Path

import numpy as np
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r200_hull4_compare import read_back
from _r220_boundary_strips import boundary_incidence
from _r221_sync_curve import curve_chain
from _r230_root_strips import export_and_compare, load_prior, strip_lines
from _r231_insert_stations import align_loop_order, insert_rails, split_outer_loop


def run(original, moved, prior, output):
    points, rows, owners = load_prior(original)
    ref_points, ref_rows, ref_owners = load_prior(moved)
    _, _, prior_owners = load_prior(prior)
    np.testing.assert_array_equal(owners, ref_owners)
    np.testing.assert_array_equal(owners, prior_owners)
    for row, ref_row in zip(rows, ref_rows, strict=True):
        np.testing.assert_array_equal(row, ref_row)

    strips = [r for r, owner in zip(rows, owners, strict=True) if owner == 9]
    chain, *_ = curve_chain(points, strips, TopoDS.Edge_s(grid.edges.FindKey(7)))
    interior = chain[1:-1]
    print(f"Rail 7: move {len(interior)} interior controls, max "
          f"{np.linalg.norm(ref_points[interior] - points[interior], axis=1).max():.3f} mm")
    points[interior] = ref_points[interior]
    xyz, chords, inserts, expected = insert_rails(points, rows, owners, len(strips))
    assert len(xyz) - len(points) == 13
    print("Rail 11: 13 extra shared points")
    expanded = [[k for a,b in zip(r, np.roll(r, -1)) for k in (a, *inserts.get((a,b), ()))] for r in rows]
    cells = split_outer_loop([r for r,o in zip(expanded, owners, strict=True) if o == 9], chords)
    ref = [ref_points[r] for r in strips]
    replacement = iter(align_loop_order(cells, xyz, ref))
    after = [next(replacement) if o == 9 else r for r,o in zip(expanded, owners, strict=True)]
    assert next(replacement, None) is None
    np.testing.assert_allclose(strip_lines(xyz, after, owners), strip_lines(ref_points, ref_rows, owners), atol=1e-7, rtol=0)
    actual_prior = read_back(prior)
    for i, owner in enumerate(owners):
        if owner != 9:
            target = ref_points[ref_rows[i]] if owner == 1 else actual_prior[i]
            np.testing.assert_allclose(xyz[after[i]], target, atol=1e-7, rtol=0)
    export_and_compare(output, prior, 232, xyz, after, owners, actual_prior, prior_owners, expected)

    path = output / "hull4-r232-ngons.fbx"
    for f in (2,4,10,24,25):
        before = boundary_incidence(original, owners, f)
        expanded_boundary = {}
        for (a,b), incidence in before.items():
            span = [a, *inserts.get((a,b), ()), b]
            expanded_boundary.update({edge:incidence for edge in zip(span, span[1:])})
        assert boundary_incidence(path, owners, f) == expanded_boundary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "original", "moved", "prior"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    run(args.original, args.moved, args.prior, args.output)

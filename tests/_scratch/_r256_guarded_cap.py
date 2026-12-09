"""Apply the measured two-row merge, Blender rotation and CAD guard to a second cap."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import _r196_trim_grid as grid
from _hull4_peak_faces import locate_peaks
from _r201_seams import write_ngons
from _r220_boundary_strips import boundary, boundary_incidence
from _r227_strip_loop import choose_start
from _r228_peak_loops import LIMIT
from _r230_root_strips import export_and_compare, load_prior
from _r253_merge_cap_rows import join_rows
from forgebridge.topology import IndexRows


def write_mesh(path, glb, xyz, rows):
    packed = IndexRows(np.concatenate(rows), np.r_[0, np.cumsum(list(map(len, rows)))])
    write_ngons(glb, path, xyz, packed)


def guarded_layout(prior, xyz, rows, owners, face, *, check_rotations=False):
    source = [r for r,o in zip(rows, owners, strict=True) if o+1 == face]
    cells = join_rows(xyz, source, face)
    at = int(np.flatnonzero(owners == face-1)[0])
    after = [r for r,o in zip(rows, owners, strict=True) if o+1 != face]
    after[at:at] = cells
    labels = np.insert(owners[owners != face-1], at, [face-1] * len(cells))
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "preflight.fbx"
        glb = prior.parent / "hull4-def9.glb"
        write_mesh(path, glb, xyz, after)
        for i in range(at, at+len(cells)):
            def accepts(row):
                trial = after.copy()
                trial[i] = row
                try:
                    write_mesh(Path(tmp) / "guard.fbx", glb, xyz, trial)
                except ValueError as exc:
                    if "float32 精度检查失败" not in str(exc):
                        raise
                    print(f"Polygon {i}: skipped loop start rejected by FBX float32 guard")
                    return False
                return True

            after[i] = choose_start(face, i, after[i], xyz, prior=path,
                                    accepts=accepts if check_rotations else None)
        write_mesh(path, glb, xyz, after)
        peaks = locate_peaks(path, [xyz[r] for r in after], labels, LIMIT)
    guarded = {entry[2] for entry in peaks if entry[1] == face}
    final, updated = [], []
    for i,(row, label) in enumerate(zip(after, labels, strict=True)):
        if i in guarded:
            original = [old for old in source if set(old) <= set(row)]
            assert len(original) == 2 and boundary(original) == boundary([row])
        else:
            original = [row]
        final.extend(original)
        updated.extend([label] * len(original))
    print(f"Face {face}: {len(source)} original cells, {len(cells)} trial strips, "
          f"{len(guarded)} restored dividers, {len(cells)+len(guarded)} retained polygons")
    return final, np.asarray(updated)


def run(prior, output, *, face=28, round_number=256):
    xyz, rows, owners = load_prior(prior)
    final, updated = guarded_layout(prior, xyz, rows, owners, face)
    export_and_compare(output, prior, round_number, xyz, final, updated, [xyz[r] for r in rows], owners, {},
                       score_faces=(face, 26, 24, 25), patch_faces=(face,), error_face=face)
    path = output / f"hull4-r{round_number}-ngons.fbx"
    for f in range(1, len(grid.faces)+1):
        assert boundary_incidence(prior, owners, f) == boundary_incidence(path, updated, f), f
    print("Verified unchanged boundary incidence on all 31 CAD faces")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)

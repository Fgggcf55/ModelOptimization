"""Bisect an over-limit CAD boundary cell using its existing rail sample nearest mid-span."""
import numpy as np
from shapely.geometry import Polygon
import _r196_trim_grid as grid
from _r220_boundary_strips import boundary


def anchored_cut(surface, bounds, row, points, uses, face, owners):
    uv, = grid.C._surface_uv(surface, bounds, [np.asarray(points)[row]])
    uv = np.asarray(uv)
    candidates = []
    for axis in (0, 1):
        cross = 1 - axis
        for side in bounds[2*cross:2*cross + 2]:
            on = np.flatnonzero(np.abs(uv[:,cross] - side) < 1e-7)
            ascending = on[np.argsort(uv[on,axis])]
            if len(ascending) < 3:
                continue
            for a, b in zip(ascending, ascending[1:]):
                pair = uses.get(tuple(sorted((row[a],row[b]))), [])
                if len(pair) != 2 or len(set(owners[j] for j in pair)) != 2:
                    break
            else:
                low, high = uv[ascending[[0,-1]],axis]
                middle = ascending[1:-1]
                anchor = middle[np.argmin(abs(uv[middle,axis] - (low+high)/2))]
                candidates.append((len(on), high - low, axis, side, anchor))
    assert candidates, f"Face {face} has no sampled CAD boundary rail in the peak cell"
    _, _, axis, side, anchor = max(candidates)
    target = uv[anchor,axis]
    crossings = []
    for j, (a,b) in enumerate(zip(uv,np.roll(uv,-1,axis=0))):
        if min(a[axis],b[axis]) < target < max(a[axis],b[axis]):
            t = (target - a[axis]) / (b[axis] - a[axis])
            target_uv = a + t*(b-a)
            if abs(target_uv[1-axis] - side) > 1e-7:
                crossings.append((j, target_uv))
    (j, target_uv), = crossings
    return row[anchor], j, target_uv, uv


def insert_in_edge(row, a, b, idx):
    where, = [j for j, x in enumerate(row) if x == a and row[(j+1)%len(row)] == b]
    return np.insert(row, where+1, idx)


def split_cells(points, rows, owners, targets):
    uses = {}
    for index, row in enumerate(rows):
        for a,b in zip(row, np.roll(row,-1)):
            uses.setdefault(tuple(sorted((a,b))), []).append(index)
    packed = [np.asarray(r) for r in rows]
    xyz = list(points)
    pairs = {}
    audit = []
    edited = set()
    for face, index in targets:
        surface, bounds, *_ = grid.faces[face-1]
        row = packed[index]
        anchor, j, uv_new, uv = anchored_cut(surface, bounds, row, xyz, uses, face, owners)
        a, b = row[j], row[(j+1)%len(row)]
        neighbor, = [i for i in uses[tuple(sorted((a,b)))] if i != index]
        assert owners[neighbor] == owners[index] and not edited.intersection((index, neighbor))
        edited.update((index,neighbor))
        audit.extend(((face,index),(face,neighbor)))
        new_id = len(xyz)
        xyz.append(surface.Value(*uv_new).Coord())
        packed[neighbor] = insert_in_edge(packed[neighbor], b, a, new_id)
        loop = insert_in_edge(row, a, b, new_id)
        lo, hi = sorted((list(loop).index(anchor), list(loop).index(new_id)))
        children = [loop[lo:hi+1], np.r_[loop[hi:],loop[:lo+1]]]
        mapped = dict(zip(row,uv,strict=True))
        mapped[new_id] = uv_new
        patches = [Polygon([mapped[k] for k in cell]) for cell in children]
        assert all(p.is_valid and p.area > 0 for p in patches)
        assert patches[0].intersection(patches[1]).area < 1e-10
        assert patches[0].union(patches[1]).symmetric_difference(Polygon(uv)).area < 1e-10
        pairs[index] = children
        print(f"Face {face}, polygon {index}, retained CAD vertex {anchor}, new internal UV "
              f"{uv_new.round(6)}, neighbor {neighbor}, child sides {[len(r) for r in children]}")
    output, labels = [], []
    for i,(row,o) in enumerate(zip(packed,owners,strict=True)):
        group = pairs.get(i,[row])
        output.extend(group)
        labels.extend([o] * len(group))
    for face, _ in targets:
        left = boundary([r for r,o in zip(rows,owners,strict=True) if o+1 == face])
        right = boundary([r for r,o in zip(output,labels,strict=True) if o+1 == face])
        assert left is not None and left == right
    return np.asarray(xyz), output, np.asarray(labels), audit


def run(prior, output):
    import hashlib
    from shutil import copyfile

    from forgebridge.topology import IndexRows
    from fbx_tools import FBX
    from wire_diff import read
    from _hull4_peak_faces import locate_peaks
    from _hull4_whole_wire import whole_wire
    import _r200_hull4_compare as product
    from _r201_seams import verify, write_ngons
    from _r221_sync_curve import curve_chain
    from OCP.TopoDS import TopoDS
    from _r220_boundary_strips import boundary_incidence, edge_uses
    from _r220_strip_score import compare
    from _r228_patch_compare import patch_compare
    from _r228_peak_loops import LIMIT

    points, rows = product.read_control_mesh(prior)
    with np.load(prior.with_suffix(".owners.npz")) as manifest:
        assert str(manifest["sha256"]) == hashlib.sha256(prior.read_bytes()).hexdigest()
        owners = manifest["owners"]
    assert len(owners) == len(rows)
    before = [points[row] for row in rows]
    peaks = locate_peaks(prior, before, owners, LIMIT)
    targets = sorted({(face, index) for _, face, index, _, _ in peaks})
    assert targets, "No above-limit patches to split"
    xyz, cells, labels, audit = split_cells(points, rows, owners, targets)
    output.mkdir(parents=True, exist_ok=True)
    path = output / "hull4-r229-ngons.fbx"
    glb = output / "hull4-def9.glb"
    copyfile(prior.parent / glb.name, glb)
    packed = IndexRows(np.concatenate(cells), np.r_[0,np.cumsum(list(map(len,cells)))])
    write_ngons(glb, path, xyz, packed)
    actual_points, actual_rows = product.read_control_mesh(path)
    actual = [actual_points[row] for row in actual_rows]
    for expected, decoded in zip(cells, actual_rows, strict=True):
        np.testing.assert_array_equal(expected, decoded)
    np.testing.assert_allclose(actual_points, xyz, atol=1e-7, rtol=0)
    np.testing.assert_array_equal(xyz[:len(points)], points)
    changed = {face for face,_ in targets}
    for face in set(owners + 1):
        if face not in changed:
            prior_group = [row for row,o in zip(rows,owners,strict=True) if o+1==face]
            after_group = [row for row,o in zip(actual_rows,labels,strict=True) if o+1==face]
            assert prior_group == after_group
        else:
            previous = boundary_incidence(prior, owners, face)
            current = boundary_incidence(path, labels, face)
            assert previous is not None and previous == current
            print(f"Face {face}: {len(current)} outside segments unchanged, "
                  f"{sum(v == (1,0) for v in current.values())} reverse pairs")
    # A split changes each parent and its opposite-edge neighbor. Confirm the
    # file contains exactly these replacements and all other editable rings survive.
    common = set(map(tuple, rows)) & set(map(tuple, actual_rows))
    assert len(rows) - len(common) == 2 * len(targets)
    assert len(actual_rows) - len(common) == 3 * len(targets)
    for face in sorted(changed):
        surface, bounds, *_ = grid.faces[face-1]
        before_edges = edge_uses(r for r,o in zip(rows,owners,strict=True) if o+1==face)
        after_edges = edge_uses(r for r,o in zip(actual_rows,labels,strict=True) if o+1==face)
        changed_edges = set(before_edges) ^ set(after_edges)
        changed_ids = np.unique(list(changed_edges))
        coords, = grid.C._surface_uv(surface, bounds, [actual_points[changed_ids]])
        print(f"Face {face} changed edge endpoints span native U "
              f"[{min(p[0] for p in coords):.6f}, {max(p[0] for p in coords):.6f}]")
    chain, *_ = curve_chain(actual_points, [r for r,o in zip(actual_rows,labels,strict=True) if o==9],
                            TopoDS.Edge_s(grid.edges.FindKey(7)))
    assert len(chain) == 29
    verify(actual_rows, actual_points, labels, {7: ({2, 10}, actual_points[chain])})
    uses = edge_uses(actual_rows)
    for i in range(len(points),len(actual_points)):
        neighbors = {b for a,b in uses if a == i}
        assert len(neighbors) == 3 and all(uses[i,j] == uses[j,i] == 1 for j in neighbors)
    print("Actual FBX", FBX(path).counts())
    print("New shared face-interior points", len(xyz) - len(points), "new CAD-boundary points 0")
    np.savez(path.with_suffix(".owners.npz"), owners=labels, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    vertices, reference_polys = read(product.ORACLE / "hull4_moi.obj")
    reference = [vertices[r][:,[0,2,1]] * [1,-1,1] for r in reference_polys]
    product.draw_comparison(output / "hull4-r229-comparison.png", reference, actual,
                            product.measure_faces(actual,labels), product_label="ForgeBridge R229 FBX (ngons)")
    whole_wire(actual, labels)
    compare((prior,path),(before,actual),(owners,labels),output / "hull4-r229-seam.png",
            faces=(10,1,5,7,27), show_vertices=True)
    patch_compare(prior, path, owners, audit, output / "hull4-r229-patches.png", after_owners=labels)
    remaining = locate_peaks(path, actual, labels, LIMIT)
    print("Remaining over-limit display triangles",len(remaining))


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output)

"""Synchronize clipped Hull4 faces and verify editable FBX polygon boundaries.

Run from the repo root with PYTHONPATH=app:tests and pass an output directory.
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

import numpy as np
from shapely.geometry.polygon import orient
from OCP.BRep import BRep_Tool
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
from OCP.gp import gp_Pnt
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS

import _r196_trim_grid as trial
import _r200_hull4_compare as product
from fbx_tools import FBX
from forgebridge import fbx
from forgebridge.glb import Scene
from forgebridge.topology import IndexRows, TopologyResult
from wire_diff import read

TARGET = (24, 25)


def locate(point, start, delta):
    fraction = np.dot(point - start, delta) / np.dot(delta, delta)
    error = np.linalg.norm(point - start - fraction * delta)
    return fraction, error


def prepare(base, owners, cell_builder=None, pole_trims=None):
    users = defaultdict(set)
    for face, (_, _, _, loops, _) in enumerate(trial.faces, 1):
        for loop in loops:
            for key, _ in loop:
                users[key].add(face)
    rings = [ring.copy() for ring, owner in zip(base, owners) if owner + 1 not in TARGET]
    labels = [owner for owner in owners if owner + 1 not in TARGET]
    uv = {}
    for face in TARGET:
        surf, _, reverse, *_ = trial.faces[face - 1]
        if cell_builder is None:
            _, cells = trial.candidate(face)
            assert len(cells) == 87
        else:
            cells = cell_builder(face)
        for cell in cells:
            coords = np.asarray(orient(cell, sign=-1 if reverse else 1).exterior.coords)[:-1]
            # GEOS may emit two representations of the same grid/trim intersection.
            coords = coords[np.linalg.norm(coords - np.roll(coords, 1, axis=0), axis=1) > 1e-10]
            uv[len(rings)] = coords
            rings.append(np.array([surf.Value(u, v).Coord() for u, v in coords]))
            labels.append(face - 1)

    inserts = {}
    endpoints = {}
    expected = {}
    labels = np.array(labels)
    for key, faces in sorted(users.items()):
        if len(faces) < 2 or not faces.intersection(TARGET):
            continue
        assert len(faces) == 2
        edge = trial.edges.FindKey(key)
        count = trial.counts[key]
        extra = trial.extra.get(key)
        xyz = trial.C._edge_samples(edge, count, extra)
        curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
        first, last = curve.FirstParameter(), curve.LastParameter()
        params = (trial.C._parameters(curve, count, first, last) if extra is None
                  else [first, *extra, last])
        # Preserve the coordinates already represented by the original product at
        # old sample positions, including the endpoints shared by other CAD edges.
        face = min(faces)
        old = np.unique(np.concatenate([r for r, o in zip(base, owners) if o == face-1]), axis=0)
        dist = np.linalg.norm(xyz[:, None] - old, axis=2)
        assert dist.min(axis=1).max() < 0.001
        anchors = old[dist.argmin(axis=1)]
        spans = defaultdict(list)
        for face in faces:
            if face in TARGET:
                surf, bounds, *_ = trial.faces[face - 1]
                if pole_trims is None:
                    line, = trial.C._surface_uv(surf, bounds, [xyz])
                else:
                    line = pole_trims[face].edge_uv(key, xyz)
            else:
                line = anchors
            line = np.asarray(line)
            for i in np.flatnonzero(labels == face - 1):
                poly = uv.get(i, rings[i])
                for j, (a, z) in enumerate(zip(poly, np.roll(poly, -1, axis=0))):
                    for s, (start, end) in enumerate(zip(line, line[1:])):
                        delta = end - start
                        tol = 1e-9 if face in TARGET else 1e-7
                        ta, ea = locate(a, start, delta)
                        if ea > tol or not -1e-8 <= ta <= 1+1e-8:
                            continue
                        tz, ez = locate(z, start, delta)
                        if ez <= tol and -1e-8 <= tz <= 1+1e-8 and abs(tz-ta) > 1e-9:
                            spans[s].append((face, i, j, np.clip(ta,0,1), np.clip(tz,0,1)))
        chain = []
        displacements = []
        for s in range(len(xyz)-1):
            rows = spans[s]
            cuts = sorted({round(float(t), 8) for *_, a, z in rows for t in (a,z)})
            assert cuts[0] == 0 and cuts[-1] == 1
            for mid in (np.array(cuts[1:])+cuts[:-1])/2:
                side = [f for f, _, _, a,z in rows if min(a,z) < mid < max(a,z)]
                assert sorted(side) == sorted(faces), (key, s, side)
            # A fraction of a UV line need not be the same fraction of a
            # B-spline edge parameter. Project the lifted CAD samples onto the
            # bounded edge span, and require that their order is preserved.
            lifts = defaultdict(list)
            for _, i, j, a, z in rows:
                if i in uv:
                    lifts[round(float(a), 8)].append(rings[i][j])
                    lifts[round(float(z), 8)].append(rings[i][(j+1) % len(rings[i])])
            low, high = map(float, params[s:s+2])
            geometry = BRep_Tool.Curve_s(TopoDS.Edge_s(edge), 0., 0.)
            positions = [low]
            for cut in cuts[1:-1]:
                lifted = gp_Pnt(*np.mean(lifts[cut], axis=0))
                projection = GeomAPI_ProjectPointOnCurve(lifted, geometry, low, high)
                assert projection.NbPoints(), (key, s, cut)
                positions.append(projection.LowerDistanceParameter())
            positions.append(high)
            assert np.all(np.diff(positions) > 0), (key, s, positions)
            points = [np.array(curve.Value(t).Coord()) for t in positions]
            points[0], points[-1] = anchors[s], anchors[s+1]
            chain.extend(points if s == 0 else points[1:])
            for _, i, j, a, z in rows:
                ia, iz = (cuts.index(round(float(t),8)) for t in (a,z))
                step = 1 if ia < iz else -1
                inserts[i,j] = [points[k] for k in range(ia+step,iz,step)]
                for corner, point in ((j,points[ia]), ((j+1)%len(rings[i]),points[iz])):
                    if i in uv:
                        displacements.append(np.linalg.norm(rings[i][corner] - point))
                    previous = endpoints.setdefault((i,corner),point)
                    assert np.linalg.norm(previous-point) < 1e-6
        expected[key] = (faces, np.array(chain))
        print(f"CAD edge {key} sides {sorted(faces)}: {len(xyz)} -> {len(chain)} points; "
              f"maximum shift from clipped UV lift {max(displacements):.3f} mm")
    # A cell can touch a boundary sample at one corner without owning a
    # boundary segment. Give every occurrence of that UV node the same position.
    snapped = {(labels[i], tuple(uv[i][j].round(12))): point
               for (i, j), point in endpoints.items() if i in uv}
    for i, coords in uv.items():
        for j, point in enumerate(coords):
            address = (labels[i], tuple(point.round(12)))
            if address in snapped:
                endpoints[i,j] = snapped[address]
    result = []
    for i, ring in enumerate(rings):
        result.append(np.array([point for j, p in enumerate(ring)
                                for point in [endpoints.get((i,j),p), *inserts.get((i,j),[])]]))
    if pole_trims is not None:
        for face, trim in pole_trims.items():
            trim.weld(result, labels, expected, face)
    return result, labels, expected


def repair_isolated_winding(rings, owners, expected):
    """Reverse an isolated inverted neighbor only if every edge improves."""
    def key(point):
        return tuple(np.round(point, 8))
    boundary = {tuple(sorted((key(a), key(z))))
                for _, chain in expected.values() for a,z in zip(chain,chain[1:])}
    uses = defaultdict(list)
    per_ring = []
    for i, ring in enumerate(rings):
        edges = []
        for a,z in zip(ring,np.roll(ring,-1,axis=0)):
            a,z = key(a),key(z)
            edge = tuple(sorted((a,z)))
            uses[edge].append(a < z)
            edges.append(edge)
        per_ring.append(edges)
    for i, edges in enumerate(per_ring):
        if owners[i]+1 in TARGET or not boundary.intersection(edges):
            continue
        if all(len(uses[e]) == 2 and uses[e][0] == uses[e][1] for e in edges):
            print(f"Correct isolated winding on neighbor face {owners[i]+1}, {len(edges)} edges")
            rings[i] = rings[i][::-1]
            for e in edges:
                uses[e][0] = not uses[e][0]


def control_points(rings, owners, expected, base, base_owners, base_file):
    """Keep original control-point identities outside the synchronized seams."""
    base_ids, = FBX(base_file).polygons()
    keep = [(ring, ids) for ring, ids, owner in zip(base, base_ids, base_owners, strict=True)
            if owner + 1 not in TARGET]
    seam = {(face,tuple(p.round(8))) for faces, chain in expected.values()
            for face in faces for p in chain}
    # Preserve connectivity to other original faces meeting a shared-edge end.
    anchor_ids = {}
    for ring, ids, owner in zip(base, base_ids, base_owners, strict=True):
        for p, original in zip(ring, ids, strict=True):
            xyz = tuple(p.round(8))
            if (owner + 1, xyz) in seam:
                anchor_ids[original] = xyz
    lookup = {}
    points, indices = [], []
    for i, (ring, owner) in enumerate(zip(rings, owners, strict=True)):
        old = {}
        if i < len(keep):
            old = {tuple(p.round(8)): v for p,v in zip(*keep[i], strict=True)}
        for p in ring:
            xyz = tuple(p.round(8))
            if (owner+1, xyz) in seam:
                key = ("seam", xyz)
            elif xyz in old and old[xyz] in anchor_ids:
                key = ("seam", anchor_ids[old[xyz]])
            elif xyz in old:
                key = ("original", old[xyz])
            else:
                key = ("face", owner, xyz)
            if key not in lookup:
                lookup[key] = len(points)
                points.append(xyz)
            indices.append(lookup[key])
    rows = IndexRows(np.array(indices), np.r_[0,np.cumsum(list(map(len,rings)))])
    return np.asarray(points), rows


def verify(indices, points, owners, expected):
    per_face = defaultdict(Counter)
    for ids, owner in zip(indices, owners, strict=True):
        per_face[owner+1].update(zip(ids, np.roll(ids,-1)))
    for key, (faces, chain) in expected.items():
        sides = sorted(faces)
        active = np.unique(np.concatenate([row for row,owner in zip(indices,owners)
                                              if owner+1 in faces]))
        ids = []
        for p in chain:
            hits = active[np.linalg.norm(points[active]-p,axis=1)<1e-6]
            assert len(hits)==1, (key, p, hits)
            ids.append(hits[0])
        same = 0
        for a,z in zip(ids,ids[1:]):
            pairs = [(per_face[f][a,z], per_face[f][z,a]) for f in sides]
            assert all(sum(pair) == 1 for pair in pairs), (key,a,z,pairs)
            same += pairs[0] == pairs[1]
        assert same == 0, (key, same)
        print(f"Edge {key}: {len(ids)-1} shared segments, {same} with same winding")


def write_ngons(glb, path, points, rows):
    scene = Scene(glb)
    try:
        # Supply the experiment's polygon layout only; the actual ngons writer,
        # origin guards, and FBX encoding remain the same as in the product.
        node, _, world = next(entry for entry in scene.walk() if 'mesh' in scene.nodes[entry[0]])
        primitive, = scene.data["meshes"][scene.nodes[node]["mesh"]]["primitives"]
        primitive["extras"].pop("forgebridgeCadSeams", None)
        local = (points/1000-world[:3,3]) @ np.linalg.inv(world[:3,:3]).T
        layout = TopologyResult(local, None, rows, (), {})
        with patch("forgebridge.topology.build_topology", return_value=layout) as build:
            fbx.export(scene, path, polygon_mode="ngons")
            build.assert_called_once()
    finally:
        scene.close()


def run(folder, *, round_number=201, cell_builder=None, pole_trims=None, layout_change=None):
    folder.mkdir(parents=True, exist_ok=True)
    base, base_owners = product.export_product(folder)
    rings, owners, expected = prepare(base, base_owners, cell_builder, pole_trims)
    repair_isolated_winding(rings, owners, expected)
    points, rows = control_points(rings, owners, expected, base, base_owners, folder / "hull4-def9.fbx")
    if layout_change is not None:
        rows, owners = layout_change(points, rows, owners)
        rings = [points[row] for row in rows]
    lengths = np.array([len(r) for r in rings])
    verify(rows, points, owners, expected)
    path = folder / f"hull4-r{round_number}-ngons.fbx"
    write_ngons(folder / "hull4-def9.glb", path, points, rows)
    actual = product.read_back(path)
    file = FBX(path)
    read_ids, = file.polygons()
    decoded = np.empty_like(points)
    for ring, polygon, source in zip(actual, read_ids, rings, strict=True):
        np.testing.assert_allclose(ring,source,atol=1e-7,rtol=0)
        decoded[polygon] = ring
    verify(read_ids, decoded, owners, expected)
    print("Verified shared segments", sum(len(chain)-1 for _,chain in expected.values()))
    print("FBX", file.counts())
    for face in TARGET:
        print("Face",face,"arities",sorted(Counter(lengths[owners==face-1]).items()))
    vertices, polygons = read(product.ORACLE/"hull4_moi.obj")
    ref_owners = np.asarray(json.loads((product.ORACLE / "moi_owner.json").read_text())["owner"])
    assert len(ref_owners) == len(polygons) and len(owners) == len(actual)
    assert set(owners) == set(ref_owners)
    actual_counts, ref_counts = np.bincount(owners), np.bincount(ref_owners)
    for face in np.argsort(-np.abs(actual_counts - ref_counts), kind="stable")[:6]:
        print(f"Whole part count gap, CAD face {face + 1}: FBX {actual_counts[face]}, MoI {ref_counts[face]}")
    reference = [(vertices[poly][:,[0,2,1]]*[1,-1,1]) for poly in polygons]
    product.draw_comparison(folder/f"hull4-r{round_number}-comparison.png", reference, actual,
                            product.measure_faces(actual, owners),
                            product_label=f"ForgeBridge R{round_number} FBX (ngons)")
    return actual, owners


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)

"""Export Hull4 def 9 through ForgeBridge and compare its FBX with the MoI OBJ."""

import argparse
import json
from pathlib import Path

import numpy as np
from matplotlib import pyplot as plt
from matplotlib.collections import LineCollection, PolyCollection

from fbx_tools import FBX
from forgebridge import cad_source, fbx
from forgebridge.glb import Scene
from forgebridge.simplification import simplify_glb
from forgebridge.surface_settings import surface_settings
from forgebridge.topology import build_topology
from wire_diff import read


DEFINITION = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad/9.xbf")
ORACLE = Path("tests/_oracle")


def read_control_mesh(path):
    """Recover all indexed FBX control points in CAD millimetres."""
    file = FBX(path)
    problems = file.validate()
    if problems:
        raise ValueError(problems)
    geometry, = file.geometry()
    polygons, = file.polygons(geometry)
    local = np.asarray(geometry.first("Vertices").props[0]).reshape(-1, 3)
    parents = {child: parent for kind, child, parent in file.connections() if kind == "OO"}
    models = {model.props[0]: model for model in file.models()}
    world = np.eye(4)
    current = parents[geometry.props[0]]
    while current:
        world = np.asarray(file.model_transform(models[current])) @ world
        current = parents[current]
    metres = (local @ world[:3, :3].T + world[:3, 3]) * file.unit_scale() / 100
    return metres * 1000, polygons


def read_back(path):
    points, polygons = read_control_mesh(path)
    return [points[poly] for poly in polygons]


def export_product(folder):
    glb = folder / "hull4-def9.glb"
    destination = folder / "hull4-def9.fbx"
    notify = lambda *args, **kwargs: None
    baseline = cad_source.baseline(DEFINITION, glb, None, notify)
    policy = surface_settings(dict(angle_deg=12, small_mm=0, rough_deg=35))
    report = simplify_glb(
        glb, 0.50, notify, cad_surfaces=baseline["surfaces"],
        default_policy=policy, cad_wiring=True,
    )
    record, = report["primitives"]
    scene = Scene(glb)
    try:
        exported = fbx.export(scene, destination, polygon_mode="ngons")
        actual = read_back(destination)
        assert len(actual) == exported["polygon_counts"]["polygons"]
        node = baseline["node"]
        _, _, world = next(entry for entry in scene.walk() if entry[0] == node)
        pos, tri, normals, _ = next(scene.primitives(node))
        primitive = scene.data["meshes"][record["mesh"]]["primitives"][record["primitive"]]
        topology = build_topology(
            pos, normals, tri, "ngons", cad_runs=primitive["extras"]["forgebridgeCadRuns"]
        )
        expected = (topology.positions @ world[:3, :3].T + world[:3, 3]) * 1000
        for read_ring, source_ring in zip(actual, topology.polygons, strict=True):
            np.testing.assert_allclose(read_ring, expected[source_ring], atol=1e-5, rtol=0)
        ends = np.cumsum(record["face_triangles"])
        owners = []
        for source in topology.source_triangles:
            faces = np.searchsorted(ends, source, side="right")
            assert np.all(faces == faces[0]) and faces[0] < len(ends)
            owners.append(faces[0])
    finally:
        scene.close()
    print(f"ForgeBridge GLB triangles: {report['output_triangles']}; FBX polygons: {len(actual)}")
    return actual, np.asarray(owners)


def draw_comparison(path, reference, actual, details, *, product_label="ForgeBridge FBX"):
    """Draw the same physical camera and UV framing in both columns."""
    fig, axes = plt.subplots(
        3, 2, figsize=(13, 8), layout="constrained",
        gridspec_kw={"height_ratios": [1.12, 1, 1]},
    )
    fig.suptitle("Hull4 def 9  /  12°  /  Editable polygon boundaries", fontsize=19)
    toward_camera = np.array([0.92, 0.37, 0.10])
    toward_camera /= np.linalg.norm(toward_camera)
    across = np.cross(toward_camera, [0, 1, 0])
    across /= np.linalg.norm(across)
    camera = np.stack([across, np.cross(across, toward_camera), toward_camera], axis=1)
    frame = np.concatenate([*reference, *actual]) @ camera[:, :2]
    lo, hi = frame.min(axis=0), frame.max(axis=0)
    margin = (hi - lo) * 0.035
    for col, (label, rings, color, fill) in enumerate([
        ("MoI OBJ", reference, "#234e75", "#e7eff7"),
        (product_label, actual, "#185c50", "#e2f0eb"),
    ]):
        ax = axes[0, col]
        polygons = [ring @ camera for ring in rings]
        polygons.sort(key=lambda ring: ring[:, 2].mean())
        ax.add_collection(PolyCollection(
            [ring[:, :2] for ring in polygons], facecolors=fill, edgecolors=color,
            linewidths=0.55,
        ))
        ax.set(xlim=(lo[0] - margin[0], hi[0] + margin[0]),
               ylim=(lo[1] - margin[1], hi[1] + margin[1]), aspect="equal")
        ax.set_axis_off()
        ax.set_title(f"{label}  |  {len(rings):,} polygons", loc="left", fontsize=14)
        for row, (face, bounds, reference_uv, actual_uv) in enumerate(details, start=1):
            ax = axes[row, col]
            uv_rings = (reference_uv, actual_uv)[col]
            start = np.array(bounds)[[0, 2]]
            span = np.array(bounds)[[1, 3]] - start
            lines = [(np.vstack([ring, ring[0]]) - start) / span for ring in uv_rings]
            ax.add_collection(LineCollection(lines, colors=color, linewidths=0.75))
            ax.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02))
            ax.set_axis_off()
            ax.set_title(f"CAD face {face}  |  {len(uv_rings)} polygons  |  UV", loc="left")
    fig.savefig(path, dpi=160, facecolor="white")
    plt.close(fig)


def measure_faces(actual, owners):
    import _r196_trim_grid as trial

    details = []
    for face in (24, 25):
        surf, bounds, *_ = trial.faces[face - 1]
        rings = [ring for ring, owner in zip(actual, owners, strict=True) if owner == face - 1]
        points, inverse = np.unique(np.concatenate(rings), axis=0, return_inverse=True)
        uv, = trial.C._surface_uv(surf, bounds, [points])
        cuts = np.cumsum([len(ring) for ring in rings[:-1]])
        actual_uv = np.split(np.asarray(uv)[inverse], cuts)
        reference_uv = trial.reference(face)
        reference_wires = trial.inner_segments(reference_uv, bounds)
        actual_wires = trial.inner_segments(actual_uv, bounds)
        recall = trial.covered(reference_wires, actual_wires)
        precision = trial.covered(actual_wires, reference_wires)
        print(f"CAD face {face}: MoI {len(reference_uv)}, FBX {len(actual_uv)}; "
              f"MoI -> FBX {recall:.4%}, FBX -> MoI {precision:.4%}")
        details.append((face, bounds, reference_uv, actual_uv))
    return details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Directory for generated CAD and comparison files")
    folder = parser.parse_args().output
    folder.mkdir(parents=True, exist_ok=True)
    actual, owners = export_product(folder)
    vertices, polygons = read(ORACLE / "hull4_moi.obj")
    ref_owners = np.asarray(json.loads((ORACLE / "moi_owner.json").read_text())["owner"])
    assert len(polygons) == len(ref_owners)
    # Map the MoI OBJ's +Y length and -Z height to ForgeBridge's +Z and +Y.
    vertices = vertices[:, [0, 2, 1]] * [1, -1, 1]
    reference = [vertices[poly] for poly in polygons]
    assert set(ref_owners) == set(owners)
    count_gaps = np.abs(np.bincount(owners) - np.bincount(ref_owners))
    print(f"Whole part: MoI {len(reference)}, FBX {len(actual)}; "
          f"sum of per-face count gaps {count_gaps.sum()}")
    details = measure_faces(actual, owners)
    draw_comparison(folder / "hull4-r200-wire-comparison.png", reference, actual, details)


if __name__ == "__main__":
    main()

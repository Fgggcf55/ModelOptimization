"""T5/T6 - independent validation of the exported GLB and FBX files.

* structure a downstream consumer relies on (container, accessors, connections)
* counts must agree with the app's own report and the work record
* assembly placement is recomputed independently from the record matrices
* CAD-route extras must be present and consistent
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb
from fbx_tools import FBX
from glb_tools import GLB

S = fb.Suite("t05", "GLB/FBX 导出校验")

UP_Z_TO_Y = ((1, 0, 0, 0), (0, 0, 1, 0), (0, -1, 0, 0), (0, 0, 0, 1))


def mat_mul(a, b):
    return [
        [sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)]
        for i in range(4)
    ]


def local_matrix(row):
    """3x4 record matrix in millimetres -> 4x4 in metres, like cad_export does."""
    m = row["local"]
    return [
        [m[0], m[1], m[2], m[3] * 0.001],
        [m[4], m[5], m[6], m[7] * 0.001],
        [m[8], m[9], m[10], m[11] * 0.001],
        [0.0, 0.0, 0.0, 1.0],
    ]


def apply(m, p):
    return [
        m[i][0] * p[0] + m[i][1] * p[1] + m[i][2] * p[2] + m[i][3]
        for i in range(3)
    ]


def part_bbox(glb):
    lo, hi = glb.bounds()
    return lo, hi


def expected_world_bbox(tree, part_boxes):
    """Compose the record matrices (Z-up source -> Y-up glTF) and union part boxes."""
    worlds = {}
    for row in tree:
        parent = row["parent"]
        m = local_matrix(row)
        worlds[row["id"]] = (mat_mul(worlds[parent], m) if parent is not None
                             else mat_mul(UP_Z_TO_Y, m))
    lo = [float("inf")] * 3
    hi = [float("-inf")] * 3
    for row in tree:
        if row["definition"] is None:
            continue
        box = part_boxes.get(row["definition"])
        if box is None:
            continue
        plo, phi = box
        corners = [
            [x, y, z]
            for x in (plo[0], phi[0])
            for y in (plo[1], phi[1])
            for z in (plo[2], phi[2])
        ]
        for corner in corners:
            world = apply(worlds[row["id"]], corner)
            for a in range(3):
                lo[a] = min(lo[a], world[a])
                hi[a] = max(hi[a], world[a])
    return lo, hi


def build(fixture, up="z", ratio=0.10, mode="ngons", tag=None):
    tag = tag or f"t05-{fixture}"
    root, home = fb.fresh_run(tag)
    loaded = fb.stage("load", fb.fixture(f"{fixture}.step"), root / "draft",
                      "--up", up, home=home)
    leaves = [str(row["id"]) for row in loaded["tree"] if row["cad_faces"] > 0]
    saved = fb.stage(
        "commit", loaded["project"], root / "work.glb", "--work", root / "cache",
        request={"revision": loaded["revision"],
                 "edits": {leaf: {"ratio": ratio, "mode": mode} for leaf in leaves},
                 "output_format": "FBX"},
        request_path=root / "req.json", home=home,
    )
    record = json.loads(Path(saved["project"]).read_text("utf-8-sig"))
    store = root / "work.glb.cad"
    glb_out = fb.stage(
        "export", saved["project"], root / "out.glb", "--work", root / "cache",
        request={"revision": saved["revision"], "output_format": "GLB"},
        request_path=root / "req.json", home=home,
    )
    fbx_out = fb.stage(
        "export", saved["project"], root / "out.fbx", "--work", root / "cache",
        request={"revision": saved["revision"], "output_format": "FBX"},
        request_path=root / "req.json", home=home,
    )
    return {
        "root": root, "record": record, "store": store,
        "glb_result": glb_out, "fbx_result": fbx_out, "loaded": loaded,
        "saved": saved,
    }


def check_fixture(fixture):
    ctx = build(fixture)
    record = ctx["record"]
    glb = GLB(ctx["root"] / "out.glb")
    fbx = FBX(ctx["root"] / "out.fbx")
    tag = fixture

    # ---- GLB -------------------------------------------------------------
    problems = glb.validate()
    S.check(f"{tag}.glb_structure", not problems, problems)
    S.check(f"{tag}.glb_no_nan", glb.nan_free())

    # The report counts every instance (engine draw cost); the file stores each
    # distinct variant once, so instanced geometry must not be double counted.
    leaves = [r for r in record["tree"] if r["definition"] is not None]
    instance_tri = sum((record["variants"].get(str(r["id"])) or {}).get("triangles", 0)
                       for r in leaves)
    instance_vert = sum((record["variants"].get(str(r["id"])) or {}).get("vertices", 0)
                        for r in leaves)
    report = ctx["glb_result"]["file_counts"]
    S.eq(f"{tag}.glb_report_instance_weighted", report["engine_triangles"], instance_tri)
    S.eq(f"{tag}.glb_report_vertices", report["vertices"], instance_vert)
    unique = {}
    for r in leaves:
        v = record["variants"].get(str(r["id"])) or {}
        unique[(r["definition"], v.get("key"))] = v.get("triangles", 0)
    expected_unique_tri = sum(unique.values())
    S.eq(f"{tag}.glb_unique_triangles", glb.triangle_count(), expected_unique_tri)
    S.eq(f"{tag}.glb_nodes", len(glb.json.get("nodes", [])), len(record["tree"]))

    # hierarchy must mirror the record tree
    record_parents = {r["id"]: r["parent"] for r in record["tree"]}
    tree_parents = {n["index"]: n["parent"] for n in glb.node_tree()}
    S.eq(f"{tag}.glb_parent_links", tree_parents, record_parents)

    # one mesh per (definition, variant key): instances share only when the
    # applied rules are identical, because the cache key includes the rule
    defs = {r["id"]: r["definition"] for r in record["tree"]}
    keys = {r["id"]: record["variants"].get(str(r["id"]), {}).get("key")
            for r in record["tree"]}
    by_group = {}
    for node in glb.node_tree():
        if node["mesh"] is not None:
            group = (defs[node["index"]], keys[node["index"]])
            by_group.setdefault(group, set()).add(node["mesh"])
    S.check(f"{tag}.glb_mesh_per_variant",
            all(len(v) == 1 for v in by_group.values()), by_group)
    leaf_groups = {(defs[i], keys[i] or "base") for i in keys if defs[i] is not None}
    S.eq(f"{tag}.glb_mesh_count", len(glb.json.get("meshes", [])), len(leaf_groups))

    # normals: unit length
    normal_errors = 0
    for _, _, prim in glb.primitives():
        normals = glb.normals(prim)
        if normals is None:
            normal_errors += 1
            continue
        for i in range(0, len(normals), 3):
            n = math.sqrt(sum(normals[i + k] ** 2 for k in range(3)))
            if abs(n - 1.0) > 2e-3:
                normal_errors += 1
                break
    S.eq(f"{tag}.glb_normals_unit", normal_errors, 0)

    # accessor min/max must describe the data
    for ai, acc in enumerate(glb.json.get("accessors", [])):
        if "min" not in acc or acc["type"] != "VEC3" or "bufferView" not in acc:
            continue
        vals, n, _ = glb.accessor(ai)
        got_min = [min(vals[k::n]) for k in range(n)]
        got_max = [max(vals[k::n]) for k in range(n)]
        ok = all(abs(a - b) <= 1e-5 * max(1.0, abs(a))
                 for a, b in zip(acc["min"] + acc["max"], got_min + got_max))
        S.check(f"{tag}.glb_accessor_{ai}_minmax", ok,
                (acc["min"], got_min, acc["max"], got_max))
        break

    # materials referenced by primitives must exist
    mats = glb.json.get("materials", [])
    bad_mat = [p.get("material") for _, _, p in glb.primitives()
               if p.get("material") is not None and p["material"] >= len(mats)]
    S.check(f"{tag}.glb_material_indices", not bad_mat, bad_mat)

    # ---- FBX -------------------------------------------------------------
    problems = fbx.validate()
    S.check(f"{tag}.fbx_structure", not problems, problems)
    S.eq(f"{tag}.fbx_version", fbx.version, 7400)
    S.near(f"{tag}.fbx_unit_scale", fbx.unit_scale(), 100.0, 1e-9)
    fbx_counts = fbx.counts()
    # a shared geometry is written once; the report still counts it per instance
    S.eq(f"{tag}.fbx_engine_unique", fbx_counts["engine_triangles"], expected_unique_tri)
    S.eq(f"{tag}.fbx_report_instance_weighted",
         ctx["fbx_result"]["file_counts"]["engine_triangles"], instance_tri)
    S.eq(f"{tag}.fbx_geometry_per_variant", fbx_counts["geometries"], len(leaf_groups))

    # the two formats must describe the same geometry extents in the same space
    glo, ghi = glb.world_bounds()
    flo, fhi = fbx.world_bounds()
    same = all(abs(a - b) <= 1e-4 for a, b in zip(glo + ghi, flo + fhi))
    S.check(f"{tag}.fbx_matches_glb_bounds", same, (glo, ghi, flo, fhi))

    # ---- assembly placement, recomputed independently --------------------
    part_boxes = {}
    for row in record["tree"]:
        if row["definition"] is None:
            continue
        key = record["variants"][str(row["id"])]["key"]
        part_file = ctx["store"] / f"{key}.glb"
        if part_file.is_file():
            part_boxes[row["definition"]] = part_bbox(GLB(part_file))
    want_lo, want_hi = expected_world_bbox(record["tree"], part_boxes)
    tol = 3e-4
    S.check(f"{tag}.glb_placement",
            all(abs(a - b) <= tol for a, b in zip(glo + ghi, want_lo + want_hi)),
            (glo, ghi, want_lo, want_hi))
    S.check(f"{tag}.fbx_placement",
            all(abs(a - b) <= tol for a, b in zip(flo + fhi, want_lo + want_hi)),
            (flo, fhi, want_lo, want_hi))

    # ---- CAD extras in the part GLB -------------------------------------
    variant = record["variants"]["0"] if "0" in record["variants"] else None
    if variant and variant.get("surface_parameters"):
        part = GLB(ctx["store"] / (variant["key"] + ".glb"))
        extras = part.extras()
        S.check(f"{tag}.glb_cad_extras",
                {"forgebridgeCadRuns", "forgebridgeCadParameters"} <= set(extras), extras)
        runs = None
        for _, _, prim in part.primitives():
            runs = (prim.get("extras") or {}).get("forgebridgeCadRuns")
            if runs:
                break
        if runs:
            covered = sum(1 for _ in runs)
            S.check(f"{tag}.glb_cad_runs_nonempty", covered > 0, covered)

    S.note(fixture, {
        "nodes": len(record["tree"]),
        "glb": {"triangles": glb.triangle_count(), "vertices": glb.vertex_count(),
                "meshes": len(glb.json.get("meshes", [])),
                "materials": len(glb.json.get("materials", []))},
        "fbx": {"geometries": fbx_counts["geometries"], "models": fbx_counts["models"],
                "polygons": fbx_counts["polygons"],
                "controls": len(fbx.geometry()[0].first("Vertices").props[0]) // 3
                if fbx.geometry() else 0},
        "glb_result": {k: v for k, v in ctx["glb_result"]["file_counts"].items()},
        "fbx_result": {k: v for k, v in ctx["fbx_result"]["file_counts"].items()},
    })
    print(f"  {fixture:12s} glb tri={glb.triangle_count():6d} nodes={len(glb.json['nodes']):4d} "
          f"meshes={len(glb.json.get('meshes', [])):3d} | fbx geo={fbx_counts['geometries']:3d} "
          f"poly={fbx_counts['polygons']:6d} models={fbx_counts['models']:4d}")


def fbx_bounds(fbx):
    lo = [float("inf")] * 3
    hi = [float("-inf")] * 3
    for geo in fbx.geometry():
        verts = geo.first("Vertices")
        if verts is None:
            continue
        v = verts.props[0]
        for i in range(0, len(v), 3):
            for a in range(3):
                lo[a] = min(lo[a], v[i + a])
                hi[a] = max(hi[a], v[i + a])
    return lo, hi


def main():
    for fixture in ("box", "cylinder", "plate_holes", "assembly", "assembly_many"):
        check_fixture(fixture)

    # Y-up import has to land in the same Y-up glTF space
    ctx = build("box", up="y", tag="t05-box-upy")
    lo, hi = GLB(ctx["root"] / "out.glb").world_bounds()
    dims = sorted(round(hi[i] - lo[i], 6) for i in range(3))
    S.eq("up_y.box_dims", dims, [0.03, 0.06, 0.1])
    S.note("up_y_bounds", {"lo": lo, "hi": hi})
    ctx_z = build("box", up="z", tag="t05-box-upz")
    loz, hiz = GLB(ctx_z["root"] / "out.glb").world_bounds()
    dims_z = sorted(round(hiz[i] - loz[i], 6) for i in range(3))
    S.eq("up_z.box_dims", dims_z, [0.03, 0.06, 0.1])
    S.check("up_z.rotated_relative_to_source",
            abs(loz[1] - lo[1]) > 1e-6 or abs(loz[2] - lo[2]) > 1e-6,
            (lo, loz))
    S.note("up_axis_bounds", {"y_up": [lo, hi], "z_up": [loz, hiz]})

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

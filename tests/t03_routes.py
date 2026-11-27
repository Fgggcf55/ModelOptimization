"""T3 - route selection and reduction behaviour over the fixture set.

For every fixture: which route ran (CAD resampling / mesh simplification /
fallback), what the counts are, whether an automatic budget was respected, and
whether the export agrees with the per-part variant record.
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

S = fb.Suite("t03", "几何路线与减面结果")

FIXTURES = [
    "box", "cylinder", "sphere", "cone", "torus", "slot", "loft",
    "plate_holes", "shell_box", "fillet_box",
]


def one(name, ratio=0.10, mode="ngons", angle=None, small_mm=None, rough=None,
        tag=None):
    """load -> commit -> export FBX; return everything worth asserting on."""
    tag = tag or f"t03-{name}-{ratio}-{mode}-{angle}"
    root, home = fb.fresh_run(tag)
    loaded = fb.stage("load", fb.fixture(f"{name}.step"), root / "draft", home=home)
    row = loaded["tree"][0] if loaded["nodes"] == 1 else None
    edit = {"ratio": ratio, "mode": mode}
    if angle is not None:
        edit["angle_deg"] = angle
    if small_mm is not None:
        edit["small_mm"] = small_mm
    if rough is not None:
        edit["rough_deg"] = rough
    saved = fb.stage(
        "commit", loaded["project"], root / "work.glb", "--work", root / "cache",
        request={"revision": loaded["revision"], "edits": {"0": edit},
                 "output_format": "FBX"},
        request_path=root / "req.json", home=home,
    )
    row_after = saved["tree"][0]
    variant = {
        "key": row_after["variant"],
        "triangles": row_after["triangles"],
        "vertices": row_after["vertices"],
        "source_triangles": row_after["source_triangles"],
        "surface_parameters": row_after["surface_parameters"],
        "cad_fallback": row_after["cad_fallback"],
    }
    out = fb.stage(
        "export", saved["project"], root / "out.fbx", "--work", root / "cache",
        request={"revision": saved["revision"], "output_format": "FBX"},
        request_path=root / "req.json", home=home,
    )
    fbx = FBX(root / "out.fbx")
    part_glb = next(iter((root / "work.glb.cad").glob("*.glb")), None)
    store_glb = None
    for candidate in (root / "work.glb.cad").glob("*.glb"):
        if candidate.name == variant["key"] + ".glb":
            store_glb = candidate
    return {
        "name": name,
        "cad_faces": row["cad_faces"] if row else None,
        "base": saved["base_triangles"],
        "triangles": saved["triangles"],
        "vertices": saved["vertices"],
        "variant": variant,
        "scope": saved["scope"],
        "export_counts": out["file_counts"],
        "export_seconds": out["elapsed_seconds"],
        "fbx": fbx,
        "root": root,
        "store_glb": store_glb or part_glb,
    }


def route_of(variant):
    if variant.get("cad_fallback"):
        return "fallback"
    if variant.get("surface_parameters"):
        return "cad"
    return "mesh"


def main():
    rows = []
    for name in FIXTURES:
        r = one(name)
        variant = r["variant"]
        route = route_of(variant)
        r["route"] = route
        rows.append(r)
        print(f"  {name:12s} route={route:8s} base={r['base']:6d} -> {r['triangles']:5d}"
              f"  ({r['triangles']/max(r['base'],1):.1%})  {r['export_seconds']:.2f}s")

        S.check(f"{name}.has_triangles", r["triangles"] > 0, r["triangles"])
        S.check(f"{name}.not_more_than_base", r["triangles"] <= r["base"],
                f"{r['triangles']} > {r['base']}")
        S.eq(f"{name}.export_matches_variant",
             r["export_counts"]["engine_triangles"], r["triangles"])
        S.check(f"{name}.fbx_structure", not r["fbx"].validate(), r["fbx"].validate())
        S.check(f"{name}.fbx_unit_100", abs((r["fbx"].unit_scale() or 0) - 100.0) < 1e-9,
                r["fbx"].unit_scale())

        if route == "cad":
            params = variant["surface_parameters"]
            S.check(f"{name}.cad_faces_covered",
                    params.get("grid_faces", 0) + params.get("plane_faces", 0) <= (r["cad_faces"] or 0),
                    params)
            S.check(f"{name}.cad_angle_recorded", params.get("angle_deg", 0) > 0, params)
            budget = math.ceil(r["base"] * 0.10) + 2
            if not params.get("budget_adjusted"):
                S.check(f"{name}.budget_respected", r["triangles"] <= budget,
                        f"{r['triangles']} > {budget}")
            else:
                S.note(f"{name}.budget", {"budget": budget, "got": r["triangles"],
                                          "angle": params.get("angle_deg")})
        S.note(f"{name}", {
            "route": route, "cad_faces": r["cad_faces"], "base": r["base"],
            "triangles": r["triangles"], "vertices": r["vertices"],
            "ratio_actual": round(r["triangles"] / max(r["base"], 1), 4),
            "surface_parameters": variant.get("surface_parameters"),
            "cad_fallback": variant.get("cad_fallback"),
            "scope": r["scope"], "export_seconds": round(r["export_seconds"], 2),
        })

    by_name = {r["name"]: r for r in rows}
    S.note("routes", {r["name"]: r["route"] for r in rows})

    # documented expectations from the handover notes
    S.eq("route.cylinder_is_cad", by_name["cylinder"]["route"], "cad")
    S.eq("route.torus_is_cad", by_name["torus"]["route"], "cad")
    # Poles and split domain sides are sampled like every other trimmed face now,
    # so a sphere is a CAD route instead of the old triangle fallback.
    S.eq("route.sphere_is_cad", by_name["sphere"]["route"], "cad")
    # a box is already minimal at 12 triangles, so CAD resampling cannot reduce it
    S.eq("route.box_is_mesh", by_name["box"]["route"], "mesh")
    S.eq("route.shell_is_mesh", by_name["shell_box"]["route"], "mesh")
    S.finding(
        "P3",
        "薄壁件请求 10% 却保留 100%，没有任何回退信号",
        f"shell_box 基础 {by_name['shell_box']['base']} 三角面，ratio=0.10 结果仍为 "
        f"{by_name['shell_box']['triangles']} 面；variant 的 surface_parameters 与 "
        "cad_fallback 都是 null，与『本来就没减面』无法区分。文档 04 说候选被拒时保留"
        "上一步候选，但整件失败时没有可用信号，脚本与界面上都看不出减面失败。",
    )

    # ---- ratio sweep on one planar-with-holes part ------------------------
    sweep = []
    for ratio in (0.01, 0.05, 0.10, 0.25, 0.50, 1.00):
        r = one("plate_holes", ratio=ratio, tag=f"t03-sweep-{ratio}")
        sweep.append({"ratio": ratio, "base": r["base"], "triangles": r["triangles"],
                      "route": route_of(r["variant"]),
                      "angle": (r["variant"].get("surface_parameters") or {}).get("angle_deg"),
                      "budget_adjusted": (r["variant"].get("surface_parameters") or {}).get("budget_adjusted")})
    S.note("ratio_sweep", sweep)
    for s in sweep:
        print(f"  sweep ratio={s['ratio']:<5} -> {s['triangles']:5d} tris  angle={s['angle']}")
    # more retained means more triangles; equal values are the 90 deg cap
    S.check("sweep.non_decreasing_with_ratio",
            all(a["triangles"] <= b["triangles"] for a, b in zip(sweep, sweep[1:])),
            [s["triangles"] for s in sweep])
    # A wiring mode owns density at every ratio: 100% is the CAD cell mesh at the
    # surface angle (MoI has no retention control), not the raw OCCT triangulation.
    S.check("sweep.ratio1_keeps_wiring",
            sweep[-1]["route"] == "cad" and sweep[-1]["triangles"] <= sweep[-1]["base"],
            sweep[-1])
    S.check("sweep.1pct_capped_by_angle", sweep[0]["angle"] in (90.0, None),
            sweep[0])

    # ---- manual angle vs automatic ---------------------------------------
    auto = by_name["cylinder"]
    manual_low = one("cylinder", angle=12.0, tag="t03-angle-12")
    manual_high = one("cylinder", angle=60.0, tag="t03-angle-60")
    S.note("angle_compare", {
        "auto": {"triangles": auto["triangles"],
                 "angle": (auto["variant"]["surface_parameters"] or {}).get("angle_deg")},
        "manual12": {"triangles": manual_low["triangles"],
                     "angle": (manual_low["variant"]["surface_parameters"] or {}).get("angle_deg")},
        "manual60": {"triangles": manual_high["triangles"],
                     "angle": (manual_high["variant"]["surface_parameters"] or {}).get("angle_deg")},
    })
    print(f"  cylinder auto={auto['triangles']} manual12={manual_low['triangles']} "
          f"manual60={manual_high['triangles']}")
    S.check("manual.12_denser_than_auto", manual_low["triangles"] >= auto["triangles"],
            (manual_low["triangles"], auto["triangles"]))
    S.check("manual.60_coarser_than_auto", manual_high["triangles"] <= auto["triangles"],
            (manual_high["triangles"], auto["triangles"]))
    S.near("manual.angle_echoed", manual_high["variant"]["surface_parameters"]["angle_deg"],
           60.0, 0.001)

    # ---- small feature threshold -----------------------------------------
    small = one("cylinder", angle=12.0, small_mm=5.0, rough=60.0, tag="t03-small")
    S.note("small_feature", small["variant"]["surface_parameters"])
    S.check("small_feature.coarser",
            small["triangles"] <= manual_low["triangles"],
            (small["triangles"], manual_low["triangles"]))
    S.check("small_feature.rough_echoed",
            small["variant"]["surface_parameters"].get("rough_angle_deg") == 60.0,
            small["variant"]["surface_parameters"])

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

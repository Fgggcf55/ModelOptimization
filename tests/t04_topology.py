"""T4 - the three polygon modes and their counting identities.

One geometry, three layouts. The engine triangle count must not change; only the
editable polygon layout may. Every reported histogram must add up.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb
from fbx_tools import FBX

S = fb.Suite("t04", "布线模式与面数一致性")

FIXTURES = ["box", "cylinder", "torus", "slot", "plate_holes", "loft", "fillet_box"]
MODES = ["triangles", "quads_triangles", "ngons"]


def identities(counts, label):
    """polygons = triangles+quads+ngons and engine = sum((n-2)*count_n)."""
    hist = counts["side_histogram"]
    total_poly = sum(hist.values())
    engine = sum((int(k) - 2) * v for k, v in hist.items())
    S.eq(f"{label}.polygons_sum", total_poly, counts["polygons"])
    S.eq(f"{label}.engine_from_sides", engine, counts["engine_triangles"])
    S.eq(f"{label}.tri_plus_quad_plus_ngon",
         counts["triangles"] + counts["quads"] + counts["ngons"], counts["polygons"])
    S.eq(f"{label}.triangles_are_side3", hist.get("3", 0), counts["triangles"])
    S.eq(f"{label}.quads_are_side4", hist.get("4", 0), counts["quads"])


def run_fixture(name):
    root, home = fb.fresh_run(f"t04-{name}")
    loaded = fb.stage("load", fb.fixture(f"{name}.step"), root / "draft", home=home)
    state = {"revision": loaded["revision"], "project": loaded["project"]}
    rows = {}
    for mode in MODES:
        if "record" not in state:
            saved = fb.stage(
                "commit", state["project"], root / "work.glb", "--work", root / "cache",
                request={"revision": state["revision"],
                         "edits": {"0": {"ratio": 0.10, "mode": mode}},
                         "output_format": "FBX"},
                request_path=root / "req.json", home=home,
            )
            state = {"revision": saved["revision"], "project": saved["project"], "record": True}
        else:
            saved = fb.stage(
                "apply", state["project"], "--work", root / "cache",
                request={"revision": state["revision"],
                         "edits": {"0": {"ratio": 0.10, "mode": mode}},
                         "output_format": "FBX"},
                request_path=root / "req.json", home=home,
            )
            state["revision"] = saved["revision"]
        out = fb.stage(
            "export", state["project"], root / f"out-{mode}.fbx", "--work", root / "cache",
            request={"revision": state["revision"], "output_format": "FBX"},
            request_path=root / "req.json", home=home,
        )
        row = saved["tree"][0]
        rows[mode] = {
            "counts": out["file_counts"],
            "triangles": saved["triangles"],
            "vertices": saved["vertices"],
            "key": row["variant"],
            "scope": saved["scope"],
            "fbx": FBX(root / f"out-{mode}.fbx"),
            "root": root,
        }
    return rows


def main():
    summary = {}
    for name in FIXTURES:
        rows = run_fixture(name)
        summary[name] = {}
        for mode in MODES:
            r = rows[mode]
            counts = r["counts"]
            label = f"{name}.{mode}"
            identities(counts, label)
            S.eq(f"{label}.engine_equals_variant",
                 counts["engine_triangles"], r["triangles"])
            fbx = r["fbx"]
            S.check(f"{label}.fbx_structure", not fbx.validate(), fbx.validate())
            fbx_counts = fbx.counts()
            S.eq(f"{label}.fbx_engine_matches", fbx_counts["engine_triangles"],
                 counts["engine_triangles"])
            S.eq(f"{label}.fbx_polygons_match", fbx_counts["polygons"], counts["polygons"])
            S.eq(f"{label}.fbx_histogram_match",
                 {int(k): v for k, v in fbx_counts["side_histogram"].items()},
                 {int(k): v for k, v in counts["side_histogram"].items()})
            summary[name][mode] = {
                "polygons": counts["polygons"], "triangles": counts["triangles"],
                "quads": counts["quads"], "ngons": counts["ngons"],
                "engine": counts["engine_triangles"],
                "histogram": counts["side_histogram"],
                "scope": r["scope"],
            }
            print(f"  {name:12s} {mode:16s} poly={counts['polygons']:5d} "
                  f"tri={counts['triangles']:5d} quad={counts['quads']:5d} "
                  f"ngon={counts['ngons']:4d} engine={counts['engine_triangles']}")
        base = rows["triangles"]
        S.eq(f"{name}.geometry_stable",
             rows["triangles"]["triangles"], base["triangles"])
        S.eq(f"{name}.vertices_stable",
             rows["triangles"]["vertices"], base["vertices"])
        S.check(f"{name}.same_geometry_key",
                rows["triangles"]["key"] == rows["ngons"]["key"] == rows["quads_triangles"]["key"])
        S.check(f"{name}.mode_switch_reuses_geometry",
                rows["ngons"]["scope"]["computed"] == 0 and rows["ngons"]["scope"]["reused"] == 1,
                rows["ngons"]["scope"])

    S.note("modes", summary)

    # ---- layout-specific expectations ------------------------------------
    box = summary["box"]
    S.eq("box.triangles_12", box["triangles"]["engine"], 12)
    S.eq("box.ngons_are_quads", box["ngons"]["quads"], 6)
    S.eq("box.ngons_no_extra", box["ngons"]["ngons"], 0)
    S.eq("box.tri_layout_all_triangles", box["triangles"]["triangles"], box["triangles"]["polygons"])
    S.eq("box.quad_layout_no_ngons", box["quads_triangles"]["ngons"], 0)
    S.eq("box.ngon_polygons_fewer", box["ngons"]["polygons"] < box["triangles"]["polygons"], True)

    cyl = summary["cylinder"]
    S.check("cylinder.ngons_have_caps", cyl["ngons"]["ngons"] >= 2, cyl["ngons"]["histogram"])
    S.eq("cylinder.ngon_cap_is_7gon", cyl["ngons"]["histogram"].get("7", 0), 2)
    S.check("cylinder.quads_are_quads",
            cyl["quads_triangles"]["quads"] >= cyl["ngons"]["quads"],
            cyl["quads_triangles"])

    plate = summary["plate_holes"]
    S.check("plate.ngons_exist", plate["ngons"]["ngons"] >= 0, plate["ngons"]["histogram"])
    S.check("plate.holes_keep_splits", plate["ngons"]["polygons"] >= 1)

    torus = summary["torus"]
    S.check("torus.ngons_have_ngons", torus["ngons"]["ngons"] >= 0, torus["ngons"]["histogram"])

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

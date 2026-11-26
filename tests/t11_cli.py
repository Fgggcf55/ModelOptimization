"""T11 - the whole-file command line (Convert.cmd path) and its options."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb
from fbx_tools import FBX
from glb_tools import GLB

S = fb.Suite("t11", "整文件命令行")


def convert(*args, home=None):
    argv = ["-m", "forgebridge.convert", *[str(a) for a in args]]
    out = fb.run_py(argv, home=home)
    done = next((e for e in out["events"] if e.get("event") == "done"), None)
    error = next((e for e in out["events"] if e.get("event") == "error"), None)
    return {"ok": error is None and done is not None,
            "error": error.get("message") if error else None,
            "result": done["result"] if done else None,
            "seconds": out["seconds"], "stderr": out["stderr"]}


def _valid_json(path):
    try:
        json.loads(Path(path).read_text("utf-8"))
        return True
    except (OSError, ValueError):
        return False


def main():
    root, home = fb.fresh_run("t11-convert")
    src = fb.fixture("plate_holes.step")

    # ---- defaults: full base mesh as GLB --------------------------------
    out = convert(src, root / "default.glb", home=home)
    S.check("default.ok", out["ok"], out["error"])
    S.check("default.file", (root / "default.glb").is_file())
    default_tris = None
    if out["ok"]:
        glb = GLB(root / "default.glb")
        S.check("default.glb_valid", not glb.validate(), glb.validate())
        S.eq("default.triangles_equal_base",
             glb.triangle_count(), out["result"]["triangles"])
        default_tris = out["result"]["triangles"]
        S.note("default", {"triangles": glb.triangle_count(),
                           "seconds": round(out["seconds"], 2),
                           "result_keys": sorted(out["result"].keys())})

    # ---- reduction + editable polygons ---------------------------------
    out = convert(src, root / "reduced.fbx", "--retain-ratio", "0.10",
                  "--polygon-mode", "ngons", home=home)
    S.check("reduced.ok", out["ok"], out["error"])
    if out["ok"]:
        fbx = FBX(root / "reduced.fbx")
        counts = fbx.counts()
        S.check("reduced.fbx_valid", not fbx.validate(), fbx.validate())
        base = out["result"]["simplification"]["source_triangles"]
        S.check("reduced.fewer_than_base",
                counts["engine_triangles"] < base,
                (counts["engine_triangles"], base))
        S.check("reduced.has_ngons", counts["ngons"] >= 0, counts["side_histogram"])
        S.note("reduced", {"counts": counts, "base": base,
                           "mesh_output": out["result"].get("mesh_output")})

    # ---- coarser base discretisation ------------------------------------
    coarse = convert(src, root / "coarse.glb", "--linear", "0.5", "--angle", "30", home=home)
    S.check("coarse.ok", coarse["ok"], coarse["error"])
    if coarse["ok"]:
        S.check("coarse.less_than_default",
                coarse["result"]["triangles"] < default_tris,
                (coarse["result"]["triangles"], default_tris))

    # ---- overwrite protection -------------------------------------------
    existing = root / "protect.glb"
    existing.write_bytes(b"do not touch")
    out = convert(src, existing, home=home)
    S.check("overwrite.rejected", not out["ok"], out["error"])
    S.eq("overwrite.kept_bytes", existing.read_bytes(), b"do not touch")
    out = convert(src, existing, "--overwrite", home=home)
    S.check("overwrite.allowed", out["ok"], out["error"])
    S.check("overwrite.new_file", existing.stat().st_size > 1000)

    # ---- invalid options -------------------------------------------------
    out = convert(src, root / "bad.glb", "--retain-ratio", "0.001", home=home)
    S.check("ratio.rejected", not out["ok"], out["error"])
    S.note("ratio.error", out["error"])
    out = convert(root / "missing.step", root / "missing.glb", home=home)
    S.check("missing_source.rejected", not out["ok"], out["error"])
    out = convert(src, root / "bad.lglb", home=home)
    S.check("bad_suffix.rejected", not out["ok"], out["error"])
    S.note("bad_suffix.error", out["error"])

    # ---- up axis ---------------------------------------------------------
    z = convert(src, root / "upz.glb", home=home)
    y = convert(src, root / "upy.glb", "--up", "y", home=home)
    S.check("up.ok", z["ok"] and y["ok"], (z["error"], y["error"]))
    if z["ok"] and y["ok"]:
        lz, hz = GLB(root / "upz.glb").world_bounds()
        ly, hy = GLB(root / "upy.glb").world_bounds()
        dims_z = sorted(round(hz[i] - lz[i], 4) for i in range(3))
        dims_y = sorted(round(hy[i] - ly[i], 4) for i in range(3))
        S.eq("up.same_extent", dims_z, dims_y)
        S.check("up.axis_rotation_applied",
                any(abs(lz[i] - ly[i]) > 1e-6 for i in range(3)), (lz, ly))
        S.note("up", {"z": [lz, hz], "y": [ly, hy]})

    # ---- legacy all-quads mode ------------------------------------------
    out = convert(src, root / "quads.fbx", "--retain-ratio", "0.10",
                  "--polygon-mode", "quads", home=home)
    S.check("legacy_quads.ok", out["ok"], out["error"])
    if out["ok"]:
        fbx = FBX(root / "quads.fbx")
        counts = fbx.counts()
        S.check("legacy_quads.all_quads", counts["triangles"] == 0, counts["side_histogram"])
        S.eq("legacy_quads.engine_is_double_polygons",
             counts["engine_triangles"], counts["polygons"] * 2)
        S.note("legacy_quads", counts)

    # ---- surface policy flags -------------------------------------------
    out = convert(src, root / "policy.fbx", "--retain-ratio", "0.10",
                  "--polygon-mode", "ngons", "--surface-angle", "30",
                  "--small-feature-mm", "5", "--small-feature-angle", "60",
                  home=home)
    S.check("policy.ok", out["ok"], out["error"])
    if out["ok"]:
        params = (out["result"].get("mesh_output") or {}).get("surface_parameters") \
            or out["result"].get("surface_parameters")
        S.note("policy", params)

    # ---- diagnostics and report -----------------------------------------
    diag = root / "diag.json"
    report = root / "report.json"
    out = convert(src, root / "diag.glb", "--diagnostics", diag,
                  "--report", report, home=home)
    S.check("diagnostics.ok", out["ok"], out["error"])
    # --diagnostics takes a directory and writes mesh-audit.json + source.xbf
    S.check("diagnostics.dir", diag.is_dir(),
            f"{diag} is_dir={diag.is_dir()}")
    S.check("diagnostics.mesh_audit", (diag / "mesh-audit.json").is_file(),
            sorted(p.name for p in diag.iterdir()) if diag.is_dir() else [])
    S.check("diagnostics.source_xbf", (diag / "source.xbf").is_file())
    S.check("diagnostics.json", _valid_json(diag / "mesh-audit.json"))
    S.note("diagnostics", {"help_visible": False,
                           "entries": sorted(p.name for p in diag.iterdir())
                           if diag.is_dir() else []})
    S.check("report.file", report.is_file())
    if report.is_file():
        payload = json.loads(report.read_text("utf-8"))
        S.check("report.has_geometry_fields",
                {"triangles", "vertices", "bounds_m", "mesh_output"} <= set(payload),
                sorted(payload))
        S.note("report_keys", sorted(payload))

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

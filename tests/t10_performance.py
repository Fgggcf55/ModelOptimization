"""T10 - timing, peak memory, and the incremental-read claim.

Measures every stage on three model sizes, and checks that processing a second
group of instances does not re-read CAD definitions that are already cached.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb

S = fb.Suite("t10", "性能与增量读取")


def timed(*args, **kwargs):
    out = fb.stage(*args, **kwargs)
    return out, None


def stage_timed(prefix, *args, **kwargs):
    """fb.stage wrapper that also returns wall time and peak memory."""
    argv = ["-m", "forgebridge.staged", *[str(a) for a in args]]
    request = kwargs.pop("request", None)
    request_path = kwargs.pop("request_path", None)
    home = kwargs.get("home")
    if request is not None:
        path = Path(request_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
        argv += ["--request", str(path)]
    raw = fb.run_py(argv, home=home)
    done = next((e for e in raw["events"] if e.get("event") == "done"), None)
    error = next((e for e in raw["events"] if e.get("event") == "error"), None)
    if error:
        raise fb.StageError(error.get("message", "error"), events=raw["events"],
                            stdout=raw["stdout"], stderr=raw["stderr"],
                            seconds=raw["seconds"], returncode=raw["returncode"])
    return done["result"], {"seconds": round(raw["seconds"], 2),
                            "peak_mb": raw.get("peak_mb")}


def one_model(name, groups=None):
    root, home = fb.fresh_run(f"t10-{name}")
    rec, t_load = stage_timed("load", "load", fb.fixture(f"{name}.step"),
                              root / "draft", home=home)
    leaves = [r["id"] for r in rec["tree"] if r["cad_faces"] > 0]
    groups = groups or [leaves]
    timings = {"load": t_load, "nodes": rec["nodes"], "leaves": len(leaves)}
    current = rec
    for gi, group in enumerate(groups):
        edits = {str(i): {"ratio": 0.10, "mode": "ngons"} for i in group}
        if gi == 0:
            saved, t = stage_timed("commit", "commit", current["project"],
                                   root / "work.glb", "--work", root / "cache",
                                   request={"revision": current["revision"], "edits": edits,
                                            "output_format": "FBX"},
                                   request_path=root / "req.json", home=home)
        else:
            saved, t = stage_timed("apply", "apply", current["project"],
                                   "--work", root / "cache",
                                   request={"revision": current["revision"], "edits": edits,
                                            "output_format": "FBX"},
                                   request_path=root / "req.json", home=home)
        current = saved
        timings[f"apply_group{gi+1}"] = dict(t, scope=saved["scope"],
                                             triangles=saved["triangles"])
        print(f"  {name:14s} group{gi+1}: {t['seconds']:6.2f}s  "
              f"peak={t['peak_mb']:7.1f} MB  reads={len(saved['scope']['cad_definitions_read'])} "
              f"computed={saved['scope']['computed']} reused={saved['scope']['reused']}")
    glb, t_glb = stage_timed("export", "export", current["project"], root / "out.glb",
                             "--work", root / "cache",
                             request={"revision": current["revision"], "output_format": "GLB"},
                             request_path=root / "req.json", home=home)
    fbx, t_fbx = stage_timed("export", "export", current["project"], root / "out.fbx",
                             "--work", root / "cache",
                             request={"revision": current["revision"], "output_format": "FBX"},
                             request_path=root / "req.json", home=home)
    timings["export_glb"] = dict(t_glb, counts=glb["file_counts"],
                                 bytes=(root / "out.glb").stat().st_size)
    timings["export_fbx"] = dict(t_fbx, counts=fbx["file_counts"],
                                 bytes=(root / "out.fbx").stat().st_size)
    timings["record"] = str(current["project"])
    timings["last"] = current
    print(f"  {name:14s} export GLB {t_glb['seconds']:6.2f}s / FBX {t_fbx['seconds']:6.2f}s")
    return root, home, timings


def main():
    results = {}

    # ---- three sizes -----------------------------------------------------
    for name in ("box", "plate_holes", "assembly"):
        root, home, timings = one_model(name)
        results[name] = {k: v for k, v in timings.items() if k != "last"}
        S.check(f"{name}.load_under_30s", timings["load"]["seconds"] < 30,
                timings["load"]["seconds"])
        S.check(f"{name}.export_under_60s",
                timings["export_fbx"]["seconds"] < 60,
                timings["export_fbx"]["seconds"])
        S.check(f"{name}.peak_under_2gb",
                (timings["export_fbx"]["peak_mb"] or 0) < 2048,
                timings["export_fbx"]["peak_mb"])

    # ---- the incremental-read claim on 120 instances ---------------------
    root, home, timings = one_model("assembly_many",
                                    groups=[[2, 3, 4, 5], [6, 7, 8, 9]])
    first = timings["apply_group1"]
    second = timings["apply_group2"]
    S.eq("many.first_group_reads_one_definition",
         len(first["scope"]["cad_definitions_read"]), 1)
    S.eq("many.second_group_reads_nothing",
         len(second["scope"]["cad_definitions_read"]), 0)
    S.check("many.second_group_reuses_cache",
            second["scope"]["reused"] >= 4, second["scope"])
    S.note("many.timings", timings)
    print(f"  assembly_many  second group reads={len(second['scope']['cad_definitions_read'])} "
          f"reused={second['scope']['reused']} computed={second['scope']['computed']}")

    # whole assembly with all 120 instances applied
    root, home, timings_all = one_model("assembly_many", groups=[[r for r in range(2, 122)]])
    S.eq("many_all.leaves", timings_all["leaves"], 120)
    S.check("many_all.export_triangles",
            timings_all["export_fbx"]["counts"]["engine_triangles"] > 0,
            timings_all["export_fbx"]["counts"])
    S.note("many_all.timings", {k: v for k, v in timings_all.items() if k != "last"})
    results["assembly_many"] = {k: v for k, v in timings_all.items() if k != "last"}

    # ---- warm cache: repeating the same rule must be fast ----------------
    rec = timings_all["last"]
    warm, tw = stage_timed("apply", "apply", rec["project"], "--work", root / "cache",
                           request={"revision": rec["revision"],
                                    "edits": {"2": {"ratio": 0.10, "mode": "ngons"}}},
                           request_path=root / "req.json", home=home)
    S.eq("warm.computed", warm["scope"]["computed"], 0)
    S.eq("warm.reused", warm["scope"]["reused"], 1)
    S.note("warm", tw)
    print(f"  warm apply: {tw['seconds']:.2f}s peak={tw['peak_mb']} MB")

    S.note("results", results)
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

"""T7 - work-record lifecycle: reopen, cache reuse, revisions, reset, relocation.

Also covers the legacy v1 record path and two concurrent applies.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb

S = fb.Suite("t07", "工作记录生命周期")


def prepare(tag, fixture="plate_holes", edits=None):
    root, home = fb.fresh_run(tag)
    loaded = fb.stage("load", fb.fixture(f"{fixture}.step"), root / "draft", home=home)
    saved = fb.stage(
        "commit", loaded["project"], root / "work.glb", "--work", root / "cache",
        request={"revision": loaded["revision"],
                 "edits": edits or {"0": {"ratio": 0.10, "mode": "ngons"}}},
        request_path=root / "req.json", home=home,
    )
    return root, home, Path(saved["project"]), loaded, saved


def main():
    root, home, record, loaded, saved = prepare("t07")
    S.check("record.exists", record.is_file(), record)
    doc = json.loads(record.read_text("utf-8-sig"))
    S.eq("record.schema", doc["schema"], "forgebridge.cad.v2")
    S.eq("record.draft_false", doc["draft"], False)
    S.eq("record.store_local", doc["store"], "work.glb.cad")
    S.check("record.store_dir", (root / "work.glb.cad" / "identity").is_file())
    S.check("record.no_temp_leftovers",
            not [p for p in root.iterdir() if p.name.startswith(".forgebridge-")],
            [p.name for p in root.iterdir()])

    # ---- one record per model ---------------------------------------------
    # Importing the same STEP again must continue the existing record instead
    # of writing a second copy of the JSON and of every cached part beside it.
    sys.path.insert(0, str(fb.APP / "app"))
    from forgebridge.staged import existing_project
    copy = root / "plate_holes.step"
    shutil.copy(fb.fixture("plate_holes.step"), copy)
    loaded2 = fb.stage("load", copy, root / "draft2", home=home)
    fb.stage("commit", loaded2["project"], root / "plate_holes.glb", "--work", root / "cache2",
             request={"revision": loaded2["revision"],
                      "edits": {"0": {"ratio": 0.10, "mode": "ngons"}}},
             request_path=root / "req2.json", home=home)
    again = existing_project(root, copy, ".glb")
    S.eq("record.reuse_same_source",
         None if again is None else again.name, "plate_holes.glb.forgebridge.json")
    S.check("record.needs_same_source", existing_project(root, fb.fixture("box.step"), ".glb") is None,
            existing_project(root, fb.fixture("box.step"), ".glb"))

    # ---- reopen ----------------------------------------------------------
    opened = fb.stage("open", record, "--work", root / "cache", home=home)
    S.eq("reopen.import_only", opened["import_only"], False)
    S.eq("reopen.revision", opened["revision"], saved["revision"])
    S.eq("reopen.triangles", opened["triangles"], saved["triangles"])
    S.eq("reopen.rules", opened["rules"], saved["rules"])
    S.eq("reopen.tree_len", opened["nodes"], saved["nodes"])

    # ---- cache reuse -----------------------------------------------------
    same = fb.stage("apply", record, "--work", root / "cache",
                    request={"revision": saved["revision"],
                             "edits": {"0": {"ratio": 0.10, "mode": "ngons"}}},
                    request_path=root / "req.json", home=home)
    S.eq("reuse.computed", same["scope"]["computed"], 0)
    S.eq("reuse.reused", same["scope"]["reused"], 1)
    S.eq("reuse.cad_reads", same["scope"]["cad_definitions_read"], [])
    S.eq("reuse.revision_bumped", same["revision"], saved["revision"] + 1)
    S.eq("reuse.triangles_stable", same["triangles"], saved["triangles"])
    S.eq("reuse.vertices_stable", same["vertices"], saved["vertices"])

    # ---- revision conflict ----------------------------------------------
    stale = fb.stage("apply", record, "--work", root / "cache",
                     request={"revision": saved["revision"],
                              "edits": {"0": {"ratio": 0.50, "mode": "triangles"}}},
                     request_path=root / "req.json", home=home, expect_ok=False)
    S.check("conflict.rejected", not stale["ok"], stale["error"])
    S.check("conflict.message", "其他窗口" in (stale["error"] or ""), stale["error"])

    # ---- a different ratio recomputes -----------------------------------
    changed = fb.stage("apply", record, "--work", root / "cache",
                       request={"revision": same["revision"],
                                "edits": {"0": {"ratio": 0.05, "mode": "ngons"}}},
                       request_path=root / "req.json", home=home)
    S.eq("change.computed", changed["scope"]["computed"], 1)
    S.check("change.triangles_less_or_equal", changed["triangles"] <= same["triangles"],
            (changed["triangles"], same["triangles"]))
    S.check("change.new_key",
            changed["tree"][0]["variant"] != same["tree"][0]["variant"])

    # ---- reset -----------------------------------------------------------
    reset = fb.stage("apply", record, "--work", root / "cache",
                     request={"revision": changed["revision"],
                              "edits": {"0": {"ratio": 0.05, "mode": "ngons"}},
                              "reset": True},
                     request_path=root / "req.json", home=home)
    S.eq("reset.triangles_zero", reset["triangles"], 0)
    S.eq("reset.rules_empty", reset["rules"], {})
    S.check("reset.variant_gone", reset["tree"][0]["variant"] is None)
    doc = json.loads(record.read_text("utf-8-sig"))
    S.check("reset.record_variants_empty", doc["variants"] == {}, doc["variants"])

    # applying again after a reset reuses the cached geometry (the store keeps it)
    again = fb.stage("apply", record, "--work", root / "cache",
                     request={"revision": reset["revision"],
                              "edits": {"0": {"ratio": 0.10, "mode": "ngons"}}},
                     request_path=root / "req.json", home=home)
    S.eq("reset.cached_after_reset", again["scope"]["computed"], 0)
    S.eq("reset.reused_after_reset", again["scope"]["reused"], 1)
    S.eq("reset.triangles_back", again["triangles"], saved["triangles"])
    cached = [p.name for p in (root / "work.glb.cad").glob("*.glb")]
    S.note("reset.files_kept", len(cached))
    S.finding(
        "P4",
        "恢复原样不回收缓存几何",
        f"reset 只移除记录里的 variant 引用，store 里仍留下 {len(cached)} 个 GLB 与 "
        "result.json；没有清理入口，反复试不同比例会让配套目录持续增长。",
    )

    # ---- relocation (record + store moved together) ---------------------
    moved = root / "moved"
    moved.mkdir()
    shutil.copy2(record, moved / record.name)
    shutil.copytree(root / "work.glb.cad", moved / "work.glb.cad")
    relocated = fb.stage("open", moved / record.name, "--work", moved / "cache", home=home)
    S.eq("relocate.triangles", relocated["triangles"], again["triangles"])
    applied = fb.stage("apply", moved / record.name, "--work", moved / "cache",
                       request={"revision": relocated["revision"],
                                "edits": {"0": {"ratio": 0.25, "mode": "ngons"}}},
                       request_path=moved / "req.json", home=home)
    S.check("relocate.apply_ok", applied["triangles"] > 0, applied["triangles"])

    # ---- record without its CAD directory -------------------------------
    orphan = root / "orphan"
    orphan.mkdir()
    shutil.copy2(record, orphan / record.name)
    missing = fb.stage("open", orphan / record.name, "--work", orphan / "cache",
                       home=home, expect_ok=False)
    S.check("orphan.rejected", not missing["ok"], missing["error"])
    S.check("orphan.message", "CAD 部件目录" in (missing["error"] or ""), missing["error"])

    # ---- cross-drive store ----------------------------------------------
    # draft store on E:, work record on D: -> the record must point at
    # %FORGEBRIDGE_CAD_HOME%/projects/<uuid> instead of copying the whole tree
    e_home = Path("E:/_fbtest_cad_home")
    e_draft_root = Path("E:/_fbtest_draft")
    for path in (e_home, e_draft_root):
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True)
    xroot, xhome = fb.fresh_run("t07-crossdrive")
    xloaded = fb.stage("load", fb.fixture("plate_holes.step"), e_draft_root / "draft",
                       home=e_home)
    xsaved = fb.stage(
        "commit", xloaded["project"], xroot / "work.glb", "--work", xroot / "cache",
        request={"revision": xloaded["revision"],
                 "edits": {"0": {"ratio": 0.10, "mode": "ngons"}}},
        request_path=xroot / "req.json", home=e_home,
    )
    xdoc = json.loads(Path(xsaved["project"]).read_text("utf-8-sig"))
    S.eq("crossdrive.store_external", xdoc.get("store_external"), True)
    S.check("crossdrive.no_local_dir", not (xroot / "work.glb.cad").exists())
    external = e_home / "projects" / xdoc["id"]
    S.check("crossdrive.external_dir", (external / "identity").is_file(), external)
    xopen = fb.stage("open", xsaved["project"], "--work", xroot / "cache", home=e_home)
    S.eq("crossdrive.reopen_triangles", xopen["triangles"], xsaved["triangles"])

    # copying the external directory next to the record must be enough
    shutil.copytree(external, xroot / "work.glb.cad")
    shutil.rmtree(external)
    portable = fb.stage("open", xsaved["project"], "--work", xroot / "cache", home=e_home)
    S.eq("crossdrive.portable_open", portable["triangles"], xsaved["triangles"])

    # ---- legacy v1 record ------------------------------------------------
    lroot, lhome = fb.fresh_run("t07-legacy")
    legacy = fb.stage("base", fb.fixture("box.step"), lroot / "legacy.glb",
                      "--work", lroot / "cache", home=lhome)
    lrecord = lroot / "legacy.glb.forgebridge.json"
    S.check("legacy.record_written", lrecord.is_file(), sorted(p.name for p in lroot.iterdir()))
    if lrecord.is_file():
        ldoc = json.loads(lrecord.read_text("utf-8-sig"))
        S.note("legacy.schema", ldoc.get("schema"))
        S.check("legacy.schema_is_v1", ldoc.get("schema") == "forgebridge.parts.v1",
                ldoc.get("schema"))
        lopen = fb.stage("open", lrecord, "--work", lroot / "cache", home=lhome)
        S.check("legacy.open_ok", lopen["triangles"] > 0, lopen["triangles"])
        lapply = fb.stage("apply", lrecord, "--work", lroot / "cache",
                          request={"revision": lopen["revision"],
                                   "edits": {"0": {"ratio": 0.10, "mode": "ngons"}}},
                          request_path=lroot / "req.json", home=lhome)
        S.check("legacy.apply_ok", lapply["triangles"] > 0, lapply["triangles"])
        lexport = fb.stage("export", lrecord, lroot / "legacy.fbx", "--work", lroot / "cache",
                           request={"revision": lapply["revision"], "output_format": "FBX"},
                           request_path=lroot / "req.json", home=lhome)
        S.check("legacy.export_ok", (lroot / "legacy.fbx").stat().st_size > 1000,
                lexport["file_counts"])

    # ---- two concurrent applies -----------------------------------------
    croot, chome, crecord, cloaded, csaved = prepare("t07-race", fixture="cylinder")
    req = croot / "race.json"
    req.write_text(json.dumps({"revision": csaved["revision"],
                               "edits": {"0": {"ratio": 0.20, "mode": "ngons"}}}),
                   encoding="utf-8")
    env = dict(__import__("os").environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["FORGEBRIDGE_CAD_HOME"] = str(chome)
    cmd = [str(fb.PY), "-m", "forgebridge.staged", "apply", str(crecord),
           "--work", str(croot / "cache"), "--request", str(req)]
    procs = [subprocess.Popen(cmd, cwd=str(fb.APP), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
             for _ in range(2)]
    outs = [p.communicate(timeout=600) for p in procs]
    codes = [p.returncode for p in procs]
    S.note("race.exit_codes", codes)
    S.note("race.messages",
           [next((json.loads(line[len(fb.PREFIX):]).get("message")
                  for line in out.decode("utf-8", "replace").splitlines()
                  if line.startswith(fb.PREFIX) and '"error"' in line), None)
            for out, _ in outs])
    S.check("race.one_winner_one_conflict", sorted(codes) == [0, 1], codes)
    raced = json.loads(crecord.read_text("utf-8-sig"))
    S.eq("race.single_revision_bump", raced["revision"], csaved["revision"] + 1)
    S.check("race.record_valid", raced["rules"], raced["rules"])

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

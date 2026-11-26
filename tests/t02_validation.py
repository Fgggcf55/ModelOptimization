"""T2 - request validation, error messages, record integrity.

Every negative case must fail with a readable Chinese message and leave the
work record untouched.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb

S = fb.Suite("t02", "参数校验与错误处理")


def build_record(run_name, fixture="box", edits=None):
    """load + commit one fixture, return (root, home, record_path)."""
    root, home = fb.fresh_run(run_name)
    folder = root / "draft"
    loaded = fb.stage("load", fb.fixture(f"{fixture}.step"), folder, home=home)
    dest = root / "work.glb"
    req = {"revision": loaded["revision"],
           "edits": edits or {"0": {"ratio": 0.1, "mode": "ngons"}}}
    saved = fb.stage("commit", loaded["project"], dest, "--work", root / "cache",
                     request=req, request_path=root / "req.json", home=home)
    return root, home, Path(saved["project"]), saved


def main():
    root, home, record, saved = build_record("t02-base")
    S.eq("commit.revision_bumped", saved["revision"], 1)
    S.eq("commit.rules_stored", saved["rules"], {"0": {"ratio": 0.1, "mode": "ngons"}})
    S.eq("commit.scope_computed", saved["scope"]["computed"], 1)

    def clone(tag):
        dst = fb.RUNS / f"t02-{tag}"
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(root, dst)
        return dst, dst / "work.glb.forgebridge.json"

    def apply_case(tag, edits, **extra):
        run, rec = clone(tag)
        req = {"revision": extra.pop("revision", 1), "edits": edits, **extra}
        return fb.stage("apply", rec, "--work", run / "cache", request=req,
                        request_path=run / "req.json", home=home, expect_ok=False)

    def expect_error(tag, out, *needles):
        ok = not out["ok"]
        S.check(f"{tag}.rejected", ok, out["error"] or "accepted")
        if ok and needles:
            S.check(f"{tag}.message", all(n in (out["error"] or "") for n in needles),
                    out["error"])
        S.note(f"{tag}.error", out["error"])
        return ok

    # ---- ratio bounds -----------------------------------------------------
    for tag, ratio in [("ratio-zero", 0), ("ratio-0.005", 0.005), ("ratio-1.5", 1.5),
                       ("ratio-negative", -0.2)]:
        out = apply_case(tag, {"0": {"ratio": ratio, "mode": "triangles"}})
        expect_error(tag, out, "0.01")
        # the record must not move
        doc = json.loads(record.read_text("utf-8-sig"))
        S.eq(f"{tag}.record_untouched", doc["revision"], 1)

    out = apply_case("ratio-nan", {"0": {"ratio": "abc", "mode": "triangles"}})
    expect_error("ratio-nan", out)
    S.note("ratio-nan.error", out["error"])

    # ---- mode -------------------------------------------------------------
    for tag, mode in [("mode-legacy-quads", "quads"), ("mode-upper", "NGONS"),
                      ("mode-empty", "")]:
        out = apply_case(tag, {"0": {"ratio": 0.1, "mode": mode}})
        expect_error(tag, out, "面类型")

    # ---- surface policy ---------------------------------------------------
    out = apply_case("angle-91", {"0": {"ratio": 0.1, "mode": "ngons", "angle_deg": 91}})
    expect_error("angle-91", out, "曲面角度")
    out = apply_case("small-negative", {"0": {"ratio": 0.1, "mode": "ngons", "small_mm": -1}})
    expect_error("small-negative", out, "小特征尺寸")
    out = apply_case("rough-0", {"0": {"ratio": 0.1, "mode": "ngons", "rough_deg": 0}})
    expect_error("rough-0", out, "小特征尺寸")

    # ---- node ids ---------------------------------------------------------
    out = apply_case("unknown-node", {"99": {"ratio": 0.1, "mode": "triangles"}})
    expect_error("unknown-node", out, "无效的部件节点")

    # ---- revision ---------------------------------------------------------
    out = apply_case("stale-revision", {"0": {"ratio": 0.1, "mode": "triangles"}}, revision=0)
    expect_error("stale-revision", out, "已由其他窗口更新")

    # ---- empty edits ------------------------------------------------------
    out = apply_case("no-edits", {})
    expect_error("no-edits", out, "请先选择")

    # ---- export rules -----------------------------------------------------
    # v1 refuses edits on export; v2 silently ignores them. Recorded as a finding.
    run, rec = clone("export-with-edits")
    before = json.loads(rec.read_text("utf-8-sig"))
    out = fb.stage("export", rec, run / "out.glb", "--work", run / "cache",
                   request={"revision": 1, "edits": {"0": {"ratio": 0.02, "mode": "triangles"}},
                            "output_format": "GLB"},
                   request_path=run / "req.json", home=home, expect_ok=False)
    after = json.loads(rec.read_text("utf-8-sig"))
    S.check("export-with-edits.exported", out["ok"], out["error"])
    S.eq("export-with-edits.rules_untouched", after["rules"], before["rules"])
    S.eq("export-with-edits.revision_untouched", after["revision"], before["revision"])
    if out["ok"]:
        S.finding(
            "P3",
            "v2 export 静默丢弃 request 里的 edits",
            "请求带 edits 时 staged 的 v1 分支会报『应用部件设置后再导出』，v2 分支"
            "(cad_workspace.process) 既不应用也不报错，只是按旧规则导出。"
            "脚本化调用者会以为设置已生效。",
        )

    run, rec = clone("export-bad-format")
    out = fb.stage("export", rec, run / "out.obj", "--work", run / "cache",
                   request={"revision": 1, "output_format": "OBJ"},
                   request_path=run / "req.json", home=home, expect_ok=False)
    expect_error("export-bad-format", out, "格式")

    run, rec = clone("export-suffix")
    out = fb.stage("export", rec, run / "out.glb", "--work", run / "cache",
                   request={"revision": 1, "output_format": "FBX"},
                   request_path=run / "req.json", home=home, expect_ok=False)
    expect_error("export-suffix", out, "格式一致")

    # existing destination must be preserved, not overwritten
    run, rec = clone("export-existing")
    occupied = run / "taken.glb"
    occupied.write_bytes(b"keep me")
    out = fb.stage("export", rec, occupied, "--work", run / "cache",
                   request={"revision": 1, "output_format": "GLB"},
                   request_path=run / "req.json", home=home, expect_ok=False)
    expect_error("export-existing", out)
    S.eq("export-existing.file_preserved", occupied.read_bytes(), b"keep me")

    # ---- commit destination rules ----------------------------------------
    run, rec = clone("commit-existing")
    out = fb.stage("commit", rec, rec, "--work", run / "cache",
                   request={"revision": 1}, request_path=run / "req.json",
                   home=home, expect_ok=False)
    expect_error("commit-existing", out)

    # commit destination is a base-model name; the record name is derived from it
    run, home2 = fb.fresh_run("t02-derived")
    loaded = fb.stage("load", fb.fixture("box.step"), run / "draft", home=home2)
    out = fb.stage("commit", loaded["project"], run / "plain.glb", "--work", run / "cache",
                   request={"revision": 0, "edits": {"0": {"ratio": 0.1, "mode": "triangles"}}},
                   request_path=run / "req.json", home=home2, expect_ok=False)
    S.check("commit-derived-name.accepted", out["ok"], out["error"])
    S.check("commit-derived-name.record_written",
            (run / "plain.glb.forgebridge.json").is_file(),
            sorted(p.name for p in run.iterdir()))
    S.check("commit-derived-name.cad_dir_written", (run / "plain.glb.cad").is_dir())

    # a non-draft record ignores a new destination instead of forking the record
    run, rec = clone("commit-nondraft-dest")
    out = fb.stage("commit", rec, run / "other.glb", "--work", run / "cache",
                   request={"revision": 1, "edits": {"0": {"ratio": 0.1, "mode": "triangles"}}},
                   request_path=run / "req.json", home=home, expect_ok=False)
    S.check("commit-nondraft-dest.accepted", out["ok"], out["error"])
    S.check("commit-nondraft-dest.no_fork", not (run / "other.glb.forgebridge.json").exists())
    if out["ok"]:
        S.finding(
            "P4",
            "已提交记录再次 commit 时目的地被静默忽略",
            "work record 已 draft=false 时，commit 的 destination 参数不生效，"
            "也没有提示；只有首存（draft=true）会用 destination 命名。",
        )

    # ---- record integrity ------------------------------------------------
    run, rec = clone("bad-tree")
    doc = json.loads(rec.read_text("utf-8-sig"))
    doc["tree"][0]["parent"] = 5
    rec.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    out = fb.stage("open", rec, "--work", run / "cache", home=home, expect_ok=False)
    expect_error("bad-tree", out, "场景树无效")

    run, rec = clone("bad-key")
    doc = json.loads(rec.read_text("utf-8-sig"))
    doc["variants"]["0"]["key"] = "not-a-hash"
    rec.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    out = fb.stage("open", rec, "--work", run / "cache", home=home, expect_ok=False)
    expect_error("bad-key", out, "缓存标识无效")

    run, rec = clone("bad-store-name")
    doc = json.loads(rec.read_text("utf-8-sig"))
    doc["store"] = "../escape"
    rec.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    out = fb.stage("open", rec, "--work", run / "cache", home=home, expect_ok=False)
    expect_error("bad-store-name", out, "工作目录名称无效")

    run, rec = clone("missing-store")
    shutil.rmtree(run / "work.glb.cad")
    out = fb.stage("open", rec, "--work", run / "cache", home=home, expect_ok=False)
    expect_error("missing-store", out, "找不到与工作记录匹配")

    run, rec = clone("bad-schema")
    doc = json.loads(rec.read_text("utf-8-sig"))
    doc["schema"] = "something.else"
    rec.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    out = fb.stage("open", rec, "--work", run / "cache", home=home, expect_ok=False)
    expect_error("bad-schema", out)
    S.finding(
        "P4",
        "未知 schema 的报错指向 v1 文案",
        f"把 schema 改成未知值时，staged 走 v1 分支，报『请选择第一步生成的 "
        f".forgebridge.json 工作记录。』（实际消息：{out['error']}）。"
        "用户看到的是选错文件，而不是版本不受支持。",
    )

    run, rec = clone("not-json")
    rec.write_text("{ this is not json", encoding="utf-8")
    out = fb.stage("open", rec, "--work", run / "cache", home=home, expect_ok=False)
    expect_error("not-json", out)

    # ---- ratio 1.0 keeps the base geometry ------------------------------
    out = apply_case("ratio-one", {"0": {"ratio": 1.0, "mode": "triangles"}})
    S.check("ratio-one.accepted", out["ok"], out["error"])
    if out["ok"]:
        res = out["result"]
        S.eq("ratio-one.triangles_equal_base", res["triangles"], res["base_triangles"])
        S.eq("ratio-one.rules", res["rules"]["0"]["ratio"], 1.0)
        S.check("ratio-one.no_surface_params", res["tree"][0]["surface_parameters"] is None)

    # ---- reset without edits: does it leak into a whole-file export? -----
    run, rec = clone("reset-only")
    out = fb.stage("commit", rec, run / "reset.glb", "--work", run / "cache",
                   request={"revision": 1, "reset": True},
                   request_path=run / "req.json", home=home, expect_ok=False)
    S.note("reset-only.outcome", out["error"] or (out["result"] or {}).get("task"))
    S.check("reset-only.not_silent_export", not out["ok"],
            "reset:true without edits exported a file instead of asking for parts")

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

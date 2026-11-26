"""T1 - import, scene tree, units, axis flag, dirty inputs.

Checks what `staged load` produces before any meshing happens.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb

S = fb.Suite("t01", "导入与场景树")


def load(name, up="z", run="t01"):
    root, home = fb.fresh_run(f"{run}-{name}-{up}")
    src = fb.fixture(f"{name}.step")
    folder = root / "draft"
    result = fb.stage("load", src, folder, "--up", up, home=home)
    return root, home, folder, result


def main():
    # ---- single solid -----------------------------------------------------
    root, home, folder, r = load("box")
    S.note("box_tree", fb.tree_summary(r))
    S.eq("box.nodes", r["nodes"], 1)
    S.eq("box.cad_faces", r["tree"][0]["cad_faces"], 6)
    S.eq("box.definition", r["tree"][0]["definition"], 0)
    S.eq("box.import_only", r["import_only"], True)
    S.eq("box.revision", r["revision"], 0)
    S.eq("box.triangles", r["triangles"], 0)
    S.eq("box.base_triangles", r["base_triangles"], 0)
    S.eq("box.draft_flag", json.loads((folder / "scene.forgebridge.json").read_text("utf-8"))["draft"], True)
    S.check("box.xbf_written", (folder / "parts" / "0.xbf").is_file())
    S.check("box.identity_file", (folder / "parts" / "identity").is_file())
    S.eq("box.no_glb_on_first_open", list((folder / "parts").glob("*.glb")), [])
    span = r["tree"][0]["reference_span"]
    S.near("box.reference_span_m", span, 0.1204, 0.002)  # diag(100,60,30) mm -> m

    # ---- up axis flag is metadata only ------------------------------------
    root, home, folder, ry = load("box", up="y")
    S.eq("up_y.recorded", ry["up"], "y")
    S.eq("up_y.tree_identical", fb.tree_summary(ry), fb.tree_summary(r))

    # ---- curved primitives: face counts ----------------------------------
    expect_faces = {
        "cylinder": 3,
        "sphere": 1,
        "cone": 2,
        "torus": 1,
        "slot": 4,
        "loft": 2,
        "plate_holes": 6,
        "shell_box": 11,
        "fillet_box": 12,
    }
    faces = {}
    for name in expect_faces:
        _, _, _, res = load(name)
        faces[name] = res["tree"][0]["cad_faces"]
    S.note("cad_faces", faces)
    for name, want in expect_faces.items():
        S.check(f"faces.{name}", faces[name] >= 1, f"{name}: {faces[name]} CAD faces")
    S.eq("faces.cylinder", faces["cylinder"], 3)
    S.eq("faces.sphere", faces["sphere"], 1)
    S.eq("faces.torus", faces["torus"], 1)

    # ---- nested assembly: definitions shared, transforms recorded ---------
    root, home, folder, a = load("assembly")
    S.note("assembly_tree", fb.tree_summary(a))
    defs = [row["definition"] for row in a["tree"]]
    S.eq("assembly.nodes", a["nodes"], 5)
    S.eq("assembly.parent_links", [row["parent"] for row in a["tree"]], [None, 0, 1, 1, 0])
    S.eq("assembly.has_assembly_nodes", sorted({row["definition"] is None for row in a["tree"]}), [False, True])
    leaf_defs = [row["definition"] for row in a["tree"] if row["definition"] is not None]
    S.eq("assembly.shared_definition", len(leaf_defs) - len(set(leaf_defs)), 1)
    S.eq("assembly.xbf_count", len(list((folder / "parts").glob("*.xbf"))), 2)
    S.check("assembly.local_transforms", all(len(row["local"]) == 12 for row in a["tree"]))
    # the sub-assembly instances must not sit at the origin
    moved = [row for row in a["tree"] if row["definition"] is not None and any(abs(v) > 1e-9 for v in row["local"][3::4])]
    S.check("assembly.translated_instances", len(moved) >= 2, f"{len(moved)} instances with translation")

    # ---- Chinese names survive the STEP round trip ------------------------
    _, _, folder, zh = load("assembly_zh")
    names = [row["name"] for row in zh["tree"]]
    S.note("zh_names", names)
    S.check("zh.names_decoded", all("\ufffd" not in n for n in names), names)
    S.check(
        "zh.names_contain_cjk",
        sum(1 for n in names if any("\u4e00" <= c <= "\u9fff" for c in n)) >= 3,
        names,
    )

    # ---- 120 instance array ----------------------------------------------
    root, home, folder, m = load("assembly_many")
    S.eq("many.nodes", m["nodes"], 122)
    cells = [row for row in m["tree"] if row["definition"] is not None]
    S.eq("many.leaf_count", len(cells), 120)
    S.eq("many.single_definition", len({row["definition"] for row in cells}), 1)
    S.eq("many.single_xbf", len(list((folder / "parts").glob("*.xbf"))), 1)
    S.check("many.distinct_positions", len({tuple(round(v, 6) for v in row["local"]) for row in cells}) == 120)

    # ---- dirty inputs must fail cleanly and leave nothing behind ---------
    for name, why in [
        ("empty", "空文件"),
        ("truncated", "截断的 STEP"),
        ("text", "非 STEP 内容"),
        ("missing", "不存在的文件"),
    ]:
        run, home2 = fb.fresh_run(f"t01-dirty-{name}")
        folder = run / "draft"
        src = run / "nope.step" if name == "missing" else fb.fixture(f"{name}.step")
        out = fb.stage("load", src, folder, home=home2, expect_ok=False)
        S.check(f"dirty.{name}.failed", not out["ok"], out["error"] or "no error raised")
        S.check(f"dirty.{name}.cleanup", not folder.exists(), f"draft dir exists={folder.exists()}")
        S.check(
            f"dirty.{name}.message",
            bool(out["error"]) and len(out["error"]) > 4,
            out["error"],
        )
        S.note(f"dirty.{name}.message", out["error"])

    # ---- wrong extension is rejected before reading ----------------------
    run, home2 = fb.fresh_run("t01-wrongext")
    out = fb.stage("load", fb.fixture("wrong_ext.iges"), run / "draft", home=home2, expect_ok=False)
    S.check("reject_wrong_extension", not out["ok"], out["error"])
    S.check("wrong_ext_no_dir", not (run / "draft").exists())

    # ---- loading into an existing folder must not overwrite --------------
    run, home2 = fb.fresh_run("t01-existing")
    folder = run / "draft"
    folder.mkdir()
    out = fb.stage("load", fb.fixture("box.step"), folder, home=home2, expect_ok=False)
    S.check("reject_existing_folder", not out["ok"], out["error"])

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

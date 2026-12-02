"""t13: tree sorting/search, similar selection, isolate, hide-converted and
undiscretisable parts are named instead of failing silently."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb

S = fb.Suite("t13", "场景树排序/搜索、选择相似、孤立、隐藏已转换、坏曲面报名字")


def pump(app, cond, timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        try:
            if cond():
                return True
        except Exception:
            pass
        time.sleep(0.02)
    return False


def flat(tree):
    out = []

    def walk(item, depth=0):
        out.append(("  " * depth) + item.text(0))
        for index in range(item.childCount()):
            walk(item.child(index), depth + 1)

    for index in range(tree.topLevelItemCount()):
        walk(tree.topLevelItem(index))
    return out


def visible_labels(tree):
    out = []

    def walk(item):
        if not item.isHidden():
            out.append(item.text(0))
            for index in range(item.childCount()):
                walk(item.child(index))

    for index in range(tree.topLevelItemCount()):
        walk(tree.topLevelItem(index))
    return out


def part_gui():
    from PySide6.QtWidgets import QApplication

    import forgebridge.gui as gui

    app = QApplication.instance() or QApplication([])
    root, home = fb.fresh_run("t13-gui")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    (root / "out").mkdir(exist_ok=True)
    w = gui.Window()
    w.show()
    app.processEvents()
    w.folder.setText(str(root / "out"))
    w.add_files([str(fb.fixture("assembly.step"))])
    S.check("gui.loaded", pump(app, lambda: w.displayed is not None and w.proc is None))
    rows = w.tree.rows
    leaves = [i for i, row in rows.items() if row.get("cad_faces")]
    S.check("gui.has_parts", len(leaves) >= 3, leaves)

    # --- 6. names ------------------------------------------------------
    names = [row["name"] for row in rows.values()]
    S.check("names.nonempty", all(name.strip() for name in names), names)
    S.check("names.no_entry_paths", not any(name.startswith("=>[") for name in names), names)
    S.check("names.no_trailing_bracket", not any(name.rstrip().endswith("]") for name in names), names)
    S.check("names.have_reference", all("reference_name" in row for row in rows.values()))
    S.note("names", names)

    # --- 2. select similar --------------------------------------------
    pins = [i for i, row in rows.items()
            if row.get("cad_faces") == rows[leaves[0]]["cad_faces"] and rows[leaves[0]]["definition"] == row.get("definition")]
    w.tree.set_checked({pins[0]})
    app.processEvents()
    w.select_similar()
    app.processEvents()
    others = {i for i in rows if rows[i].get("definition") == rows[pins[0]]["definition"] and rows[i].get("mesh") is not None}
    S.check("similar.selects_definition_mates", others <= w.tree.checked_nodes,
            {"checked": sorted(w.tree.checked_nodes), "expected": sorted(others)})
    S.check("similar.keeps_original", pins[0] in w.tree.checked_nodes)

    # --- 3. isolate ----------------------------------------------------
    view = w.cad_view
    S.check("isolate.view_has_objects", bool(view.objects), len(view.objects))
    w.isolate_btn.click()
    app.processEvents()
    S.check("isolate.checked", w.isolate_btn.isChecked())
    hidden = set(w.cad_view.hidden)
    # Everything the viewport draws, minus the island.  Keying this off 'mesh'
    # is what left the not-yet-converted parts on screen as wireframes.
    expected_hidden = set(view.objects) - w.isolated_nodes
    S.eq("isolate.hides_others", hidden, expected_hidden)
    S.check("isolate.hides_every_drawn_object", expected_hidden <= hidden,
            {"missing": sorted(expected_hidden - hidden)})
    S.note("isolate.unconverted_hidden",
           sorted(i for i in hidden if rows[i].get("mesh") is None))
    # A part that has not been converted has no mesh, and it is still drawn
    # (as its B-rep wireframe).  The assembly fixture above converts everything,
    # so the case is pinned on rows shaped like the ones a fresh STEP load has.
    from forgebridge import gui as _gui
    fresh_rows = {0: {"definition": 11, "mesh": None, "name": "unconverted"},
                  1: {"definition": 12, "mesh": 3, "name": "converted"},
                  2: {"definition": None, "mesh": None, "name": "group"}}
    S.eq("isolate.hides_unconverted",
         _gui.hidden_nodes(fresh_rows, {1}), {0})
    S.eq("isolate.keeps_island",
         _gui.hidden_nodes(fresh_rows, {0, 1}), set())
    S.eq("isolate.skips_pure_groups",
         _gui.hidden_nodes(fresh_rows, {0}), {1})
    S.check("isolate.keeps_selected_visible", not (hidden & w.isolated_nodes))
    # the hidden presentations must really leave the viewer, not just the set
    for node in sorted(hidden):
        S.check(f"isolate.erased_{node}", not view.context.IsDisplayed(view.objects[node]))
    w.isolate_btn.click()
    app.processEvents()
    S.eq("isolate.restores", set(w.cad_view.hidden), set())
    for node in sorted(hidden):
        S.check(f"isolate.restored_{node}", view.context.IsDisplayed(view.objects[node]))
    S.check("isolate.shortcut", w.shortcut_isolate.key().toString() == "Alt+Q",
            w.shortcut_isolate.key().toString())

    # The chip can be toggled while another page is in front (the preview after
    # an export, say). Applying the island only to the visible page left the CAD
    # view drawing every occurrence, so going back showed all the wireframes
    # with 孤立 still lit.
    w.stack.setCurrentWidget(w.preview)
    app.processEvents()
    w.isolate_btn.click()
    app.processEvents()
    again = set(view.objects) - w.isolated_nodes
    S.eq("isolate.reaches_cad_from_preview", set(view.hidden), again)
    w.stack.setCurrentWidget(view)
    app.processEvents()
    S.check("isolate.cad_page_shows_only_island",
            all(view.context.IsDisplayed(view.objects[i])
                for i in w.isolated_nodes if i in view.objects)
            and not any(view.context.IsDisplayed(view.objects[i]) for i in again),
            {"drawn": sorted(i for i in view.objects
                             if view.context.IsDisplayed(view.objects[i]))})
    w.isolate_btn.click()
    app.processEvents()

    # --- 5. hide converted --------------------------------------------
    w.hide_converted_btn.click()
    app.processEvents()
    S.eq("hide.nothing_converted_yet", set(w.cad_view.hidden), set())
    w.hide_converted_btn.click()
    app.processEvents()

    # --- 4. search -----------------------------------------------------
    target = rows[leaves[0]]["name"]
    w.search_btn.click()
    app.processEvents()
    S.check("search.row_visible", w.search_row.isVisible())
    w.search_edit.setText(target)
    app.processEvents()
    shown = visible_labels(w.tree)
    S.check("search.matches_name", target in shown, shown)
    S.check("search.hides_unrelated",
            len(shown) < len(flat(w.tree)), {"shown": shown, "all": flat(w.tree)})
    w.search_btn.click()
    app.processEvents()
    S.check("search.cleared", len(visible_labels(w.tree)) == len(flat(w.tree)), visible_labels(w.tree))
    S.check("search.row_hidden", not w.search_row.isVisible())

    # --- 7. multi-selection must not be wiped by a stray click ---------
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QMouseEvent

    tree = w.tree

    def click(point, modifiers=Qt.NoModifier):
        viewport = tree.viewport()
        for kind in (QMouseEvent.MouseButtonPress, QMouseEvent.MouseButtonRelease):
            event = QMouseEvent(kind, QPoint(point), QPoint(point), Qt.LeftButton,
                                Qt.LeftButton, modifiers)
            app.sendEvent(viewport, event)
        app.processEvents()

    first, second = leaves[0], leaves[1]
    tree.set_checked({first})
    app.processEvents()
    click(tree.visualItemRect(tree.row_items[second]).center())
    S.eq("select.plain_click_replaces", set(tree.checked_nodes), {second})
    click(tree.visualItemRect(tree.row_items[first]).center(), Qt.ControlModifier)
    S.eq("select.ctrl_click_adds", set(tree.checked_nodes), {first, second})
    click(tree.visualItemRect(tree.row_items[first]).center(), Qt.ControlModifier)
    S.eq("select.ctrl_click_removes", set(tree.checked_nodes), {second})
    click(tree.visualItemRect(tree.row_items[first]).center(), Qt.ShiftModifier)
    S.eq("select.shift_click_adds", set(tree.checked_nodes), {first, second})

    # clicking the box of the only selected row clears it
    from PySide6.QtWidgets import QStyle, QStyleOptionViewItem
    item = tree.row_items[first]
    index = tree.indexFromItem(item, 0)
    option = QStyleOptionViewItem()
    tree.initViewItemOption(option)
    tree.itemDelegateForIndex(index).initStyleOption(option, index)
    option.rect = tree.visualRect(index)
    box = tree.style().subElementRect(QStyle.SE_ItemViewItemCheckIndicator, option, tree)
    tree.set_checked({first})
    app.processEvents()
    click(box.center())
    S.eq("select.box_click_clears_only_one", set(tree.checked_nodes), set())

    tree.set_checked({first, second})
    app.processEvents()
    rect = tree.visualItemRect(tree.row_items[second])
    click(QPoint(rect.center().x(), rect.bottom() + 80))
    S.eq("select.empty_click_keeps", set(tree.checked_nodes), {first, second})
    tree.pick_occurrence(-1, "add")
    app.processEvents()
    S.eq("select.viewport_miss_keeps", set(tree.checked_nodes), {first, second})
    tree.pick_occurrence(-1, "replace")
    app.processEvents()
    S.eq("select.explicit_replace_still_clears", set(tree.checked_nodes), set())
    tree.set_checked([])
    app.processEvents()

    # --- 1. sort by faces ---------------------------------------------
    w.tree.set_checked({leaves[0]})
    w.retain_ratio.setValue(0.10)
    w.apply_selection()
    S.check("sort.applied", pump(
        app, lambda: w.proc is None and str(leaves[0]) in (w.displayed.get("rules") or {})))
    w.tree.set_checked([])
    app.processEvents()
    w.sort_btn.click()
    app.processEvents()
    S.check("sort.checked", w.sort_btn.isChecked())
    S.check("sort.tree_matches_build", w.tree.sort_by_faces)
    rules = w.displayed.get("rules") or {}
    converted = [i for i in w.tree.rows if str(i) in rules]
    S.check("sort.has_converted", bool(converted), converted)
    S.eq("sort.column_header", w.tree.headerItem().text(1), "CAD / 三角面")
    for node in converted:
        text = w.tree.row_items[node].text(1)
        S.check(f"sort.column_counts_{node}",
                text.split("/")[-1].strip().replace(",", "").isdigit(), text)
    never = next(i for i, row in w.tree.rows.items()
                 if row.get("cad_faces") and str(i) not in rules and row.get("mesh") is not None)
    S.check("sort.column_unknown_triangles",
            w.tree.row_items[never].text(1).strip().endswith("—"),
            w.tree.row_items[never].text(1))

    def sibling_groups(tree):
        groups = []

        def walk(item):
            kids = [item.child(index) for index in range(item.childCount())]
            groups.append([(kid.data(0, 32), str(kid.data(0, 32)) in rules, kid.childCount())
                           for kid in kids])
            for kid in kids:
                walk(kid)
        for index in range(tree.topLevelItemCount()):
            walk(tree.topLevelItem(index))
        return [group for group in groups if len(group) > 1]

    for group in sibling_groups(w.tree):
        flags = [1 if converted_flag else 0 for _, converted_flag, kids in group if not kids]
        S.check("sort.converted_first", flags == sorted(flags, reverse=True), group)
        faces = [w.tree.rows[node]["triangles"] for node, converted_flag, kids in group
                 if not kids and converted_flag]
        S.check("sort.faces_descending", faces == sorted(faces, reverse=True), faces)
        kinds = [1 if kids else 0 for _, _, kids in group]
        S.check("sort.subassemblies_first", kinds == sorted(kinds, reverse=True), group)
    S.note("sort.order", flat(w.tree))
    w.sort_btn.click()
    app.processEvents()
    S.check("sort.restores_natural", not w.tree.sort_by_faces)

    # --- 5b. hide converted after a conversion -------------------------
    w.hide_converted_btn.click()
    app.processEvents()
    rules = w.displayed.get("rules") or {}
    S.eq("hide.converted_hidden", set(w.cad_view.hidden),
         {i for i in w.tree.rows if str(i) in rules})
    w.hide_converted_btn.click()
    app.processEvents()
    S.eq("hide.restored", set(w.cad_view.hidden), set())
    w.close()
    return [str(root)]


def part_core():
    """Undiscretisable parts must be named and skipped, not abort the batch."""
    import forgebridge.cad_workspace as workspace
    from forgebridge.cad_source import UndiscretizedPart

    root, home = fb.fresh_run("t13-core")
    loaded = fb.stage("load", fb.fixture("assembly.step"), root / "draft", home=home)
    record = Path(loaded["project"])
    leaves = [row["id"] for row in loaded["tree"] if row["cad_faces"]]
    victim = leaves[0]
    victim_name = next(row["name"] for row in loaded["tree"] if row["id"] == victim)
    real = workspace.part_variant

    def fake(store, row, rule, scope):
        if row["id"] == victim:
            raise UndiscretizedPart(
                f'部件「{row["name"]}」有 2 个 CAD 曲面未能完整离散',
                part=row["name"], faces=2)
        return real(store, row, rule, scope)

    workspace.part_variant = fake
    try:
        edits = {str(i): dict(ratio=0.1, mode="ngons") for i in leaves}
        result = workspace.process(record, action="apply", edits=edits,
                                   revision=loaded["revision"])
    finally:
        workspace.part_variant = real
    reported = [item["name"] for item in result.get("fallbacks") or []]
    S.eq("core.skipped_part_named", reported, [victim_name])
    S.check("core.reason_names_part",
            victim_name in (result["fallbacks"][0]["reason"] if result.get("fallbacks") else ""),
            result.get("fallbacks"))
    rows = {row["id"]: row for row in result["tree"]}
    S.check("core.row_keeps_fallback_reason", bool(rows[victim].get("cad_fallback")),
            rows[victim].get("cad_fallback"))
    S.eq("core.other_parts_still_converted", len(result["rules"]), len(leaves) - 1)

    # exporting must name every part it cannot discretise
    workspace.part_variant = fake
    try:
        workspace.process(record, action="export", destination=root / "out.glb",
                          output_format="GLB", revision=result["revision"])
        S.check("core.export_reports_names", False, "no error raised")
    except UndiscretizedPart as exc:
        S.check("core.export_reports_names", victim_name in str(exc), str(exc))
    finally:
        workspace.part_variant = real
    return [str(root)]


def part_big():
    """A part too dense to pave keeps its triangles instead of stopping export."""
    import json
    import forgebridge.cad_workspace as workspace

    root, home = fb.fresh_run("t13-big")
    loaded = fb.stage("load", fb.fixture("assembly.step"), root / "draft", home=home)
    record = Path(loaded["project"])
    leaves = [row["id"] for row in loaded["tree"] if row["cad_faces"]]
    edits = {str(i): dict(ratio=1.0, mode="ngons") for i in leaves}
    previous = os.environ.get("FORGEBRIDGE_PAVE_MAX_TRIANGLES")
    os.environ["FORGEBRIDGE_PAVE_MAX_TRIANGLES"] = "1"  # every part is over the cap
    try:
        applied = workspace.process(record, action="apply", edits=edits,
                                    revision=loaded["revision"])
        doc = json.loads(record.read_text(encoding="utf-8-sig"))
        S.eq("big.cap_recorded", {v.get("pave_limit") for v in doc["variants"].values()}, {1})
        S.eq("big.rule_kept", {r["mode"] for r in applied["rules"].values()}, {"ngons"})
        S.check("big.reason_names_cap",
                all("铺格上限 1" in (v.get("cad_fallback") or "")
                    for v in doc["variants"].values()), doc["variants"])
        exported = workspace.process(record, action="export", destination=root / "out.fbx",
                                     output_format="FBX", revision=applied["revision"])
        report = json.loads((root / "out.fbx.report.json").read_text(encoding="utf-8"))
        S.eq("big.degraded_named", sorted(report.get("degraded_to_triangles") or {}),
             sorted({row["name"] for row in applied["tree"] if row["cad_faces"]}))
        S.eq("big.export_is_triangles", report["file_counts"]["polygons"],
             report["file_counts"]["triangles"])
        S.eq("big.result_reports_degraded", sorted(exported.get("degraded_to_triangles") or {}),
             sorted(report["degraded_to_triangles"]))
    finally:
        if previous is None:
            os.environ.pop("FORGEBRIDGE_PAVE_MAX_TRIANGLES", None)
        else:
            os.environ["FORGEBRIDGE_PAVE_MAX_TRIANGLES"] = previous

    # A part whose cells are built but whose layout is refused must not stop the
    # batch either: it keeps the rule the user chose and exports as triangles.
    from forgebridge.topology import TopologyError

    root2, home2 = fb.fresh_run("t13-big-refuse")
    loaded2 = fb.stage("load", fb.fixture("assembly.step"), root2 / "draft", home=home2)
    record2 = Path(loaded2["project"])
    leaves2 = [row["id"] for row in loaded2["tree"] if row["cad_faces"]]
    victim = leaves2[0]
    victim_name = next(row["name"] for row in loaded2["tree"] if row["id"] == victim)
    real = workspace.part_variant

    def refuse(store, row, rule, scope):
        if row["id"] == victim and rule["mode"] != "triangles":
            raise TopologyError("polygon layout exceeds configured face/vertex limit "
                                "(9000000 faces, 10 source vertices)")
        return real(store, row, rule, scope)

    workspace.part_variant = refuse
    try:
        refused = workspace.process(record2, action="apply",
                                    edits={str(i): dict(ratio=1.0, mode="ngons") for i in leaves2},
                                    revision=loaded2["revision"])
        rows = {row["id"]: row for row in refused["tree"]}
        S.eq("refuse.rule_kept", refused["rules"][str(victim)]["mode"], "ngons")
        S.check("refuse.reason_on_row",
                "超出上限" in (rows[victim].get("cad_fallback") or ""),
                rows[victim].get("cad_fallback"))
        S.eq("refuse.others_keep_ngons", refused["rules"][str(leaves2[1])]["mode"], "ngons")
        exported = workspace.process(record2, action="export", destination=root2 / "out.fbx",
                                     output_format="FBX", revision=refused["revision"])
        S.eq("refuse.export_names_part", sorted(exported.get("degraded_to_triangles") or {}),
             [victim_name])
    finally:
        workspace.part_variant = real
    return [str(root), str(root2)]


def part_view_fallback():
    """A refused polygon layout costs the layout, not the view of the model."""
    import json
    import struct

    import numpy as np

    from forgebridge.preview_geometry import load_geometry

    root, _home = fb.fresh_run("t13-view-fallback")
    glb = root / "quad.glb"
    positions = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], np.float32)
    indices = np.array([0, 1, 2, 0, 2, 3], np.uint16)
    blob = positions.tobytes() + indices.tobytes() + b"\x00\x00"
    doc = {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "quad"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "mode": 4}]}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3",
             "min": [0, 0, 0], "max": [1, 1, 0]},
            {"bufferView": 1, "componentType": 5123, "count": 6, "type": "SCALAR"},
        ],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 48},
                        {"buffer": 0, "byteOffset": 48, "byteLength": 12}],
        "buffers": [{"byteLength": len(blob)}],
    }
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    body = struct.pack("<II", len(text), 0x4E4F534A) + text
    body += struct.pack("<II", len(blob), 0x004E4942) + blob
    glb.write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + len(body)) + body)

    previous = os.environ.get("FORGEBRIDGE_MAX_FACES")
    try:
        os.environ["FORGEBRIDGE_MAX_FACES"] = "1"   # one quad needs two faces
        shown = load_geometry(glb, polygon_mode="ngons")
        S.eq("view.fallback_geometries", shown.summary.get("polygon_fallback_geometries"), 1)
        S.eq("view.fallback_triangles", shown.summary["triangles"], 2)
        S.eq("view.fallback_mode", shown.summary.get("preview_mode"), "full_mesh")
        S.check("view.fallback_warns",
                any("按三角面显示" in w for w in shown.warnings), shown.warnings)
        S.check("view.fallback_keeps_source",
                shown.geometries[0].edges is None and len(shown.geometries[0].triangles) == 2,
                shown.geometries[0].topology)

        os.environ["FORGEBRIDGE_MAX_FACES"] = "10"
        paved = load_geometry(glb, polygon_mode="ngons")
        S.check("view.fallback_only_when_needed",
                "polygon_fallback_geometries" not in paved.summary, paved.summary.get("preview_mode"))
        S.eq("view.fallback_quad_merged", paved.summary.get("instance_polygon_counts", {}).get("quad", 0)
             or paved.summary.get("instance_polygon_counts", {}).get("quads", 0), 1)
    finally:
        if previous is None:
            os.environ.pop("FORGEBRIDGE_MAX_FACES", None)
        else:
            os.environ["FORGEBRIDGE_MAX_FACES"] = previous
    return [str(root)]


def main():
    keep = []
    keep += part_gui()
    keep += part_core()
    keep += part_big()
    keep += part_view_fallback()
    S.note("runs", keep)
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

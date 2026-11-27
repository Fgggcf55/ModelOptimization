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
    expected_hidden = {i for i, row in rows.items() if row.get("mesh") is not None
                       and i not in w.isolated_nodes}
    S.eq("isolate.hides_others", hidden, expected_hidden)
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


def main():
    keep = []
    keep += part_gui()
    keep += part_core()
    S.note("runs", keep)
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

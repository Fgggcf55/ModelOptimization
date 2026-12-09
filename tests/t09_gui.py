"""T9 - drive the real desktop window headlessly (Qt offscreen).

Loads a model, checks the scene tree, applies a rule, exports, reopens the
record and restores a part - all through the shipped Window methods, with the
same QProcess worker the GUI uses.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_OPENGL", "software")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb

S = fb.Suite("t09", "GUI 桌面交互")


def pump(app, cond, timeout=420.0, label=""):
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


def main():
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        # A headless/portable interpreter has no Qt stack; the GUI test then SKIPs
        # instead of failing, so a fresh clone's run_all does not report a defect
        # that belongs to the environment.
        print("  [SKIP] PySide6 不可用（%s），跳过 GUI 测试" % exc)
        return S.finish()

    import forgebridge.gui as gui

    app = QApplication.instance() or QApplication([])
    root, home = fb.fresh_run("t09-gui")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    outdir = root / "out"
    outdir.mkdir()

    w = gui.Window()
    S.check("window.created", w is not None)
    w.show()
    app.processEvents()
    w.folder.setText(str(outdir))

    # the three view-stage buttons and the light palette are gone
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QPushButton

    texts = [b.text() for b in w.findChildren(QPushButton)]
    S.check("ui.view_stage_buttons_removed",
            not any(t in ("原始CAD", "部件处理结果", "导出预览", "原始网格", "处理后网格")
                    for t in texts), texts)
    S.check("ui.no_switch_attribute", not hasattr(w, "switch"))
    window_colour = app.palette().color(QPalette.Window)
    S.check("ui.dark_palette", window_colour.lightness() < 80, window_colour.name())
    S.check("ui.dark_stylesheet", "#0e1418" in app.styleSheet(), app.styleSheet()[:80])

    # product identity: name, logo, and the removed record/output row
    from PySide6.QtWidgets import QLabel, QFrame

    S.check("ui.product_title", w.windowTitle().startswith("STP转换器"), w.windowTitle())
    S.eq("ui.product_brand",
         [x.text() for x in w.findChildren(QLabel) if x.objectName() == "brand"],
         ["STP转换器"])
    S.check("ui.window_icon", not w.windowIcon().isNull())
    S.check("ui.no_record_row", not hasattr(w, "file_info") and not hasattr(w, "open_btn"))
    S.check("ui.logo_asset_exists",
            (fb.APP / "app/forgebridge/assets/logo.png").is_file(),
            fb.APP / "app/forgebridge/assets/logo.png")

    # ---- load ------------------------------------------------------------
    started = time.time()
    w.add_files([str(fb.fixture("plate_holes.step"))])
    ok = pump(app, lambda: w.displayed is not None and w.proc is None)
    S.check("load.finished", ok, f"seconds={time.time()-started:.1f}")
    S.check("load.no_error", not w.last_error, w.last_error)
    if not ok:
        S.note("log", w.log.toPlainText()[-4000:])
        return S.finish()

    result = w.displayed
    S.eq("load.cad", result.get("cad"), True)
    S.eq("load.import_only", result.get("import_only"), True)
    S.eq("load.nodes", result["nodes"], 1)
    S.eq("load.cad_faces", result["tree"][0]["cad_faces"], 12)
    S.eq("tree.rows", len(w.tree.rows), 1)
    S.check("load.view_or_error",
            w.cad_view is not None or bool(w.view_error),
            f"cad_view={w.cad_view is not None} error={w.view_error}")
    S.note("view", {"cad_view": w.cad_view is not None, "view_error": w.view_error})
    S.eq("load.status_busy_cleared", w.is_busy, False)

    # Display modes must cycle without error, and 网格＋实体 -> 实体 must rebuild the
    # CAD presentation (round 193: the old boundary flag used to leave the wireframe
    # stuck on the solid).  This cannot see the pixels, but it walks the path; a
    # headless box without a native view skips it instead of failing.
    view = getattr(w.cad_view, "view", None) if w.cad_view is not None else None
    if view is not None:
        w.view_error = None
        for mode in ("网格＋实体", "实体", "网格", "实体"):
            w.display_mode.setCurrentText(mode)
            app.processEvents()
        S.check("display.mode_cycle", w.view_error is None, w.view_error)
    else:
        S.finding("P4", "本机没有原生 CAD 视口，跳过显示模式循环", w.view_error)

    # the metrics card must sit flush with the scene-tree card
    from PySide6.QtWidgets import QFrame as _QFrame

    cards = [f for f in w.findChildren(_QFrame) if f.objectName() == "card"]
    metrics = [f for f in w.findChildren(_QFrame) if f.objectName() == "metrics"]
    S.check("layout.cards_found", bool(cards) and bool(metrics), (len(cards), len(metrics)))
    if cards and metrics:
        left = min(cards, key=lambda c: c.mapTo(w, c.rect().topLeft()).x())
        left_bottom = left.mapTo(w, left.rect().bottomLeft()).y()
        metrics_bottom = metrics[0].mapTo(w, metrics[0].rect().bottomLeft()).y()
        S.eq("layout.metrics_flush_with_tree", metrics_bottom, left_bottom)
        S.note("layout", {"left_bottom": left_bottom, "metrics_bottom": metrics_bottom})

    # ---- select, set controls, apply ------------------------------------
    node = result["tree"][0]["id"]
    w.tree.set_checked([node])
    S.eq("selection.checked", list(w.tree.checked_nodes), [node])

    # 7 键：视口左上角显示所选对象的三角面与顶点数
    S.check("stats.hidden_initially", not w.view_stats.isVisible(), w.view_stats.isVisible())
    w.shortcut_stats.activated.emit()
    app.processEvents()
    S.check("stats.shown", w.view_stats.isVisible(), w.view_stats.isVisible())
    S.check("stats.text_has_name",
            "Open CASCADE" in w.view_stats.text() or "部件" in w.view_stats.text(),
            w.view_stats.text())
    w.shortcut_stats.activated.emit()
    app.processEvents()
    S.check("stats.hidden_again", not w.view_stats.isVisible(), w.view_stats.isVisible())

    w.retain_ratio.setValue(0.10)
    ngons = w.polygon_mode.findData("ngons")
    S.check("controls.ngons_present", ngons >= 0, ngons)
    w.polygon_mode.setCurrentIndex(ngons)
    w.format.setCurrentText("FBX")
    edits = w._edit_options()
    S.eq("controls.edits", edits.get(str(node), {}).get("mode"), "ngons")
    S.near("controls.ratio", edits.get(str(node), {}).get("ratio", 0), 0.10, 1e-9)

    w.apply_selection()
    applied = pump(app, lambda: w.proc is None and w.displayed["revision"] >= 1)
    S.check("apply.finished", applied, w.last_error)
    S.check("apply.no_error", not w.last_error, w.last_error)
    if applied:
        rec = Path(w.displayed["project"])
        S.check("apply.record_written", rec.is_file(), rec)
        S.eq("apply.revision", w.displayed["revision"], 1)
        S.eq("apply.triangles_positive", w.displayed["triangles"] > 0, True)
        S.eq("apply.rules", w.displayed["rules"][str(node)]["mode"], "ngons")
        w.tree.set_checked([node])
        app.processEvents()
        w._update_view_stats()
        converted = w.tree.rows.get(node, {})
        S.check("stats.matches_converted_row",
                f"{int(converted.get('triangles') or 0):,}" in w.view_stats.text()
                and f"{int(converted.get('vertices') or 0):,}" in w.view_stats.text(),
                w.view_stats.text())
        S.check("apply.metrics_filled", w.numbers[0].text().strip() not in ("", "0"),
                w.numbers[0].text())
        S.check("apply.log_mentions_parts",
                "仅处理所选部件" in w.log.toPlainText() or "已应用" in w.log.toPlainText(),
                w.log.toPlainText()[-300:])
        S.eq("apply.draft_untouched_flag", w.draft_touched, False)
        # the CAD panel reports its own metric fields
        w.tree.set_checked([node])
        app.processEvents()
        S.eq("apply.metric_names", [n.text() for n in w.names],
             ["已转换三角面", "已转换顶点", "已转换部件"])
        S.eq("apply.metric_triangles", w.numbers[0].text(), f"{w.displayed['triangles']:,}")
        S.eq("apply.metric_parts", w.numbers[2].text(), "1 / 1")
        S.check("apply.priors_hidden", all(p.isHidden() for p in w.priors),
                [p.text() for p in w.priors])
        S.check("apply.selection_note",
                "1,228" in w.selection_note.text() and "128" in w.selection_note.text(),
                w.selection_note.text())
        S.check("ui.no_surface_panel",
                not hasattr(w, "surface_hint") and not hasattr(w, "surface_fields")
                and not hasattr(w, "surface_toggle"))
        S.check("ui.no_log_panel", not hasattr(w, "log_panel"))
        S.note("panel", {"numbers": [n.text() for n in w.numbers],
                         "names": [n.text() for n in w.names],
                         "selection_note": w.selection_note.text()})

    # ---- export ----------------------------------------------------------
    before = set(p.name for p in outdir.iterdir())
    w.export_assembly()
    exported = pump(app, lambda: w.proc is None and w.last_result is not None
                    and w.last_result.get("task") == "export")
    S.check("export.finished", exported, w.last_error)
    S.check("export.no_error", not w.last_error, w.last_error)
    files = [p for p in outdir.iterdir() if p.suffix.lower() == ".fbx"]
    S.check("export.file_written", bool(files), sorted(p.name for p in outdir.iterdir()))
    if files:
        from fbx_tools import FBX

        fbx = FBX(files[0])
        S.check("export.fbx_valid", not fbx.validate(), fbx.validate())
        counts = fbx.counts()
        S.eq("export.counts_match_screen",
             counts["engine_triangles"], w.displayed["file_counts"]["engine_triangles"])
        S.check("export.report_written",
                Path(str(files[0]) + ".report.json").is_file())
        S.note("export", {"file": str(files[0]), "counts": counts,
                          "bytes": files[0].stat().st_size,
                          "seconds": w.last_result.get("elapsed_seconds")})

    # ---- reopen the record in a second window ---------------------------
    record = Path(w.displayed["project"])
    w2 = gui.Window()
    w2.show()
    w2.folder.setText(str(outdir))
    w2.open_record(record)
    reopened = pump(app, lambda: w2.proc is None and w2.displayed is not None)
    S.check("reopen.finished", reopened, w2.last_error)
    if reopened:
        S.eq("reopen.import_only", w2.displayed.get("import_only"), False)
        S.eq("reopen.triangles", w2.displayed["triangles"], w.displayed["triangles"])
        S.eq("reopen.tree_rows", len(w2.tree.rows), 1)

        # ---- restore (恢复原样) ----------------------------------------
        w2.tree.set_checked([w2.tree.rows[0]["id"]])
        w2.restore_btn.click()
        restored = pump(app, lambda: w2.proc is None and w2.displayed["triangles"] == 0)
        S.check("restore.finished", restored, w2.last_error)
        S.eq("restore.triangles_zero", w2.displayed["triangles"], 0)
        S.eq("restore.rules_empty", w2.displayed["rules"], {})

        # ---- selection survives a conversion, and Ctrl+Z undoes it --------
        node2 = w2.tree.rows[0]["id"]
        w2.tree.set_checked([node2])
        w2.retain_ratio.setValue(0.10)
        app.processEvents()
        revision = w2.displayed["revision"]
        w2.apply_selection()
        S.check("select.apply_finished",
                pump(app, lambda: w2.proc is None and w2.displayed["revision"] > revision),
                w2.last_error)
        S.eq("select.kept_after_apply", set(w2.tree.checked_nodes), {node2})
        S.check("select.rules_applied", str(node2) in w2.displayed["rules"], w2.displayed["rules"])
        S.check("select.undo_available", bool(w2.undo_stack), len(w2.undo_stack))
        revision = w2.displayed["revision"]
        w2.undo_last()
        S.check("select.undo_finished",
                pump(app, lambda: w2.proc is None and w2.displayed["revision"] > revision),
                w2.last_error)
        S.eq("select.undo_removed_rule", w2.displayed["rules"].get(str(node2)), None)
        S.eq("select.kept_after_undo", set(w2.tree.checked_nodes), {node2})

        w2.select_all_parts()
        app.processEvents()
        S.eq("shortcut.select_all", set(w2.tree.checked_nodes), set(w2.tree.rows))
        w2.clear_selection()
        app.processEvents()
        S.eq("shortcut.clear_all", w2.tree.checked_nodes, set())

    # ---- cancel a long job ----------------------------------------------
    w3 = gui.Window()
    w3.show()
    w3.add_files([str(fb.fixture("assembly_many.step"))])
    pump(app, lambda: w3.proc is not None or w3.displayed is not None, timeout=30)
    if w3.proc is not None:
        w3.cancel()
        cancelled = pump(app, lambda: w3.proc is None, timeout=120)
        S.check("cancel.returns_to_idle", cancelled, "worker did not stop")
        S.eq("cancel.no_result", w3.displayed is None, True)
    else:
        S.check("cancel.covered", False, "import finished before it could be cancelled")

    S.note("log_tail", w.log.toPlainText()[-3000:])
    for window in (w, w2, w3):
        try:
            window.close()
        except Exception:
            pass
    app.processEvents()
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

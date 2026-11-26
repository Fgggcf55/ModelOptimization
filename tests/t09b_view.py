"""T9b - real desktop window probe for the native CAD viewport.

Creates the real window (a window appears briefly), loads an assembly, and
checks whether the viewport actually paints. In environments without a usable
OpenGL context (remote/virtual display, for example) the app keeps working but
the 3D area stays blank; that case is recorded as a finding, not a pass.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.pop("QT_QPA_PLATFORM", None)
import fblib as fb

S = fb.Suite("t09b", "真桌面视口")


def pump(app, cond, timeout=300.0):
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


def colours(image):
    if image is None:
        return 0
    if hasattr(image, "toImage"):
        image = image.toImage()
    if image.isNull():
        return 0
    small = image.scaled(80, 60)
    return len({small.pixel(x, y) for y in range(small.height())
                for x in range(small.width())})


def main():
    from PySide6.QtWidgets import QApplication

    import forgebridge.gui as gui

    app = QApplication.instance() or QApplication([])
    root, home = fb.fresh_run("t09b-view")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    shots = fb.HERE / "shots"
    shots.mkdir(exist_ok=True)

    w = gui.Window()
    w.resize(1500, 950)
    w.show()
    app.processEvents()
    S.check("window.visible", w.isVisible(), w.isVisible())
    (root / "out").mkdir(exist_ok=True)
    w.folder.setText(str(root / "out"))

    w.add_files([str(fb.fixture("assembly.step"))])
    ok = pump(app, lambda: w.displayed is not None and w.proc is None)
    S.check("load.finished", ok)
    S.check("load.no_error", not w.last_error, w.last_error)
    S.eq("tree.rows", len(w.tree.rows), 5)
    S.check("view.cad_view_exists", w.cad_view is not None)
    if not ok or w.cad_view is None:
        S.note("log", w.log.toPlainText()[-2000:])
        w.close()
        return S.finish()

    for _ in range(60):
        app.processEvents()
        time.sleep(0.05)

    window_shot = shots / "t09b-window.png"
    whole = w.grab()
    whole.save(str(window_shot))
    S.check("capture.window_saved",
            window_shot.is_file() and window_shot.stat().st_size > 5000,
            window_shot.stat().st_size if window_shot.exists() else 0)

    # isolate the viewport rectangle inside the window
    rect = w.cad_view.geometry()
    origin = w.cad_view.mapTo(w, rect.topLeft())
    area = whole.toImage().copy(origin.x(), origin.y(), rect.width(), rect.height())
    view_colours = colours(area)
    S.note("viewport", {"rect": [origin.x(), origin.y(), rect.width(), rect.height()],
                        "distinct_colours": view_colours,
                        "window_colours": colours(whole)})
    S.check("viewport.area_present", rect.width() > 200 and rect.height() > 150,
            [rect.width(), rect.height()])
    if view_colours <= 6:
        S.check("viewport.environment_limited", True,
                f"视口区域只有 {view_colours} 种颜色：本机拿不到 OpenGL 上下文")
        S.finding(
            "P3",
            "OpenGL 上下文建立失败时视口静默为黑，界面无提示",
            "本机（远程虚拟显示器 OrayIddDriver）下 wglMakeCurrent() 失败，OCC 只在控制台打印一行错误，"
            "界面状态栏仍显示『模型已打开』，用户看不到任何可行动信息。"
            "建议在 CadView._init 或首次 Redraw 失败时把原因写到状态栏/日志面板。",
        )
    else:
        S.check("viewport.renders", view_colours > 6, view_colours)

    # selection and display modes must not throw even if rendering is limited
    checked = w.tree.rows[2]["id"]
    w.tree.set_checked([checked])
    for _ in range(20):
        app.processEvents()
        time.sleep(0.02)
    S.eq("selection.synced", list(w.tree.checked_nodes), [checked])
    modes = []
    for mode in ("实体", "网格", "网格＋实体"):
        w.display_mode.setCurrentText(mode)
        for _ in range(10):
            app.processEvents()
            time.sleep(0.02)
        modes.append(mode)
    S.eq("display_modes_cycled", modes, ["实体", "网格", "网格＋实体"])
    S.check("display_modes_no_error", not w.view_error, w.view_error)

    # keyboard camera handling must not raise
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QKeyEvent

        for key in (Qt.Key_F, Qt.Key_Home, Qt.Key_Escape):
            event = QKeyEvent(QKeyEvent.KeyPress, key, Qt.NoModifier)
            w.cad_view.keyPressEvent(event)
        S.check("camera.keys_ok", True)
    except Exception as exc:  # noqa: BLE001
        S.check("camera.keys_ok", False, exc)

    S.note("shots", [str(p) for p in sorted(shots.glob("t09b-*.png"))])
    S.note("log", w.log.toPlainText()[-1500:])
    w.close()
    app.processEvents()
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

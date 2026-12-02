"""Scratch: 孤立后，被隐藏的\"减面件\"还留着高亮线框吗？

    python tests/_scratch/ghost_probe.py            # 现状
    python tests/_scratch/ghost_probe.py fixed      # 改后（同一脚本，比对用）

减面件（reduced）在 CAD 视图里不是换颜色，而是用 HilightWithColor 染的。
OCCT 的 Erase() 只摘主表现，高亮表现仍挂着 —— 那就是孤立后还亮着的线框。
"""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

import fblib as fb  # noqa: E402

ORANGE = (255, 140, 0)


def pump(app, cond, timeout=300):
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


def orange_pixels(view, tag):
    """Real GL dump: widget.grab() cannot see a WA_PaintOnScreen GL surface."""
    path = Path(__file__).resolve().parent / ("ghost_%s.png" % tag)
    view.view.Dump(str(path))
    from PySide6.QtGui import QImage
    img = QImage(str(path))
    w, h = img.width(), img.height()
    hits = 0
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            c = img.pixelColor(x, y)
            r, g, b = c.red(), c.green(), c.blue()
            if r > 150 and 60 < g < 190 and b < 90:
                hits += 1
    return hits, (w, h)


def main():
    from PySide6.QtWidgets import QApplication
    import forgebridge.gui as gui

    app = QApplication.instance() or QApplication([])
    root, home = fb.fresh_run("ghost-probe")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    (root / "out").mkdir(exist_ok=True)
    w = gui.Window()
    w.show()
    app.processEvents()
    w.folder.setText(str(root / "out"))
    w.add_files([str(fb.fixture("assembly.step"))])
    ok = pump(app, lambda: w.displayed is not None and w.proc is None)
    print("loaded", ok)

    view = w.cad_view
    ids = sorted(view.objects)
    island, ghost = ids[0], ids[1]

    # pretend the other part is a reduced one: that is the tint path that
    # leaves a highlight presentation behind
    view.reduced = {ghost}
    view._style(ghost)
    app.processEvents()
    print("ghost hilighted before isolate:", view.context.IsHilighted(view.objects[ghost]))
    before, size = orange_pixels(view, "before")
    print("orange pixels before:", before, size)

    w.tree.set_checked({island})
    app.processEvents()
    w.isolate_btn.click()
    app.processEvents()
    after, _ = orange_pixels(view, "after")
    print("hidden", sorted(view.hidden))
    print("ghost hilighted after isolate:", view.context.IsHilighted(view.objects[ghost]))
    print("ghost still displayed:", view.context.IsDisplayed(view.objects[ghost]))
    print("orange pixels after:", after, size)
    print("dumps in", Path(__file__).resolve().parent)
    verdict = "GHOST STILL DRAWN" if after > before * 0.5 and after > 20 else "CLEAN"
    print(verdict)


if __name__ == "__main__":
    main()

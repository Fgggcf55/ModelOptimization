"""画一张孤立前后对比图（实机 GL 截图，不是示意图）。

    python tests/_scratch/fig_isolate.py [out.png]
"""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

import fblib as fb  # noqa: E402

OUT = HERE.parent.parent / "docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/isolate-fix.png"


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


def shot(view, path):
    view._redraw()
    for _ in range(6):
        view.view.Redraw()
    view.view.Dump(str(path))
    return path


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage, QPainter, QColor, QFont
    import forgebridge.gui as gui

    app = QApplication.instance() or QApplication([])
    root, home = fb.fresh_run("fig-isolate")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    (root / "out").mkdir(exist_ok=True)
    w = gui.Window()
    w.show()
    app.processEvents()
    w.folder.setText(str(root / "out"))
    w.add_files([str(fb.fixture("assembly.step"))])
    pump(app, lambda: w.displayed is not None and w.proc is None)
    w.display_mode.setCurrentText("网格")
    w._display_mode("网格")
    app.processEvents()

    view = w.cad_view
    island = sorted(view.objects)[0]
    left = shot(view, root / "all.png")
    print("drawn before", sorted(i for i, o in view.objects.items()
                                 if view.context.IsDisplayed(o)))

    # the real path: the chip is clicked while the preview page is in front
    w.stack.setCurrentWidget(w.preview)
    app.processEvents()
    w.tree.set_checked({island})
    app.processEvents()
    w.isolate_btn.click()
    app.processEvents()
    w.stack.setCurrentWidget(view)
    app.processEvents()
    right = shot(view, root / "island.png")
    print("drawn after", sorted(i for i, o in view.objects.items()
                                if view.context.IsDisplayed(o)))

    a, b = QImage(str(left)), QImage(str(right))
    gap, label, pad = 16, 40, 16
    canvas = QImage(a.width() + b.width() + gap + pad * 2,
                    max(a.height(), b.height()) + label + pad * 2,
                    QImage.Format_RGB32)
    canvas.fill(QColor(255, 255, 255))
    p = QPainter(canvas)
    p.setPen(QColor(30, 30, 30))
    p.setFont(QFont("Microsoft YaHei", 13))
    p.drawText(pad, pad + 22, "孤立前：3 个部件（网格显示方式，全是线框）")
    p.drawText(pad + a.width() + gap, pad + 22, "孤立后：只剩 1 个部件")
    p.drawImage(pad, pad + label - 8, a)
    p.drawImage(pad + a.width() + gap, pad + label - 8, b)
    p.end()
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(out))
    print("saved", out)


if __name__ == "__main__":
    main()

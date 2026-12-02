"""Scratch: 在三维预览那一页点孤立，再切回 CAD 视图，别件还在吗？

    python tests/_scratch/isolate_elsewhere_probe.py
"""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

import fblib as fb  # noqa: E402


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


def drawn(view):
    return sorted(i for i, o in view.objects.items() if view.context.IsDisplayed(o))


def main():
    from PySide6.QtWidgets import QApplication
    import forgebridge.gui as gui

    app = QApplication.instance() or QApplication([])
    root, home = fb.fresh_run("isolate-elsewhere")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    (root / "out").mkdir(exist_ok=True)
    w = gui.Window()
    w.show()
    app.processEvents()
    w.folder.setText(str(root / "out"))
    w.add_files([str(fb.fixture("assembly.step"))])
    ok = pump(app, lambda: w.displayed is not None and w.proc is None)
    print("loaded", ok, "cad now", w.stack.currentWidget() is w.cad_view)
    view = w.cad_view
    island = sorted(view.objects)[0]
    print("drawn before", drawn(view))

    # the island is chosen while the preview page is the current one
    w.stack.setCurrentWidget(w.preview)
    app.processEvents()
    w.tree.set_checked({island})
    app.processEvents()
    w.isolate_btn.click()
    app.processEvents()
    print("isolate chip", w.isolate_btn.isChecked(), "hidden", sorted(view.hidden))

    w.stack.setCurrentWidget(view)
    app.processEvents()
    left = drawn(view)
    print("back on the CAD page, drawn", left)
    extra = [i for i in left if i != island]
    print("OTHERS STILL DRAWN", extra)
    print("ELSEWHERE FAIL" if extra else "ELSEWHERE PASS")


if __name__ == "__main__":
    main()

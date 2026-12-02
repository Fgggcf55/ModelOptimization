"""Scratch: 孤立着的时候再转一次，场景重建后别件还在吗？

    python tests/_scratch/isolate_rebuild_probe.py
"""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

import fblib as fb  # noqa: E402


def pump(app, cond, timeout=420):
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
    objs = sorted(i for i, o in view.objects.items() if view.context.IsDisplayed(o))
    lines = sorted(i for i, h in view.lines.items() if _shown(h[0]))
    return objs, lines


def _shown(struct):
    try:
        return struct.IsDisplayed()
    except Exception:
        return False


def main():
    from PySide6.QtWidgets import QApplication
    import forgebridge.gui as gui

    app = QApplication.instance() or QApplication([])
    root, home = fb.fresh_run("isolate-rebuild")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    (root / "out").mkdir(exist_ok=True)
    w = gui.Window()
    w.show()
    app.processEvents()
    w.folder.setText(str(root / "out"))
    w.add_files([str(fb.fixture("assembly.step"))])
    pump(app, lambda: w.displayed is not None and w.proc is None)

    parts = [i for i, r in (w.tree.rows or {}).items() if r.get("definition") is not None]
    w.tree.set_checked(set(parts))
    app.processEvents()
    w.apply_selection()
    pump(app, lambda: w.proc is None and w.displayed.get("revision", 0) >= 1)
    w.display_mode.setCurrentText("网格")
    w._display_mode("网格")
    app.processEvents()
    view = w.cad_view
    print("after convert, drawn", drawn(view))

    island = sorted(view.objects)[0]
    w.tree.set_checked({island})
    app.processEvents()
    w.isolate_btn.click()
    app.processEvents()
    print("isolated", island, "hidden", sorted(view.hidden), "drawn", drawn(view))

    # another conversion pass while the island is on: the scene gets rebuilt
    w.tree.set_checked(set(parts))
    app.processEvents()
    w.apply_selection()
    pump(app, lambda: w.proc is None and w.displayed.get("revision", 0) >= 2)
    app.processEvents()
    print("rebuilt, revision", w.displayed.get("revision"), "hidden", sorted(view.hidden))
    objs, lines = drawn(view)
    print("drawn after rebuild", objs, lines)
    extra = [i for i in objs + lines if i != island]
    print("OTHERS STILL DRAWN", extra)
    print("REBUILD FAIL" if extra else "REBUILD PASS")


if __name__ == "__main__":
    main()

"""Scratch: does 孤立 clear every other part when nothing has been converted yet?

    python tests/_scratch/isolate_probe.py
"""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

import fblib as fb  # noqa: E402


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


def main():
    from PySide6.QtWidgets import QApplication
    import forgebridge.gui as gui

    app = QApplication.instance() or QApplication([])
    root, home = fb.fresh_run("isolate-probe")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    (root / "out").mkdir(exist_ok=True)
    w = gui.Window()
    w.show()
    app.processEvents()
    w.folder.setText(str(root / "out"))
    w.add_files([str(fb.fixture("assembly.step"))])
    ok = pump(app, lambda: w.displayed is not None and w.proc is None)
    print("loaded", ok, "cad", bool(w.displayed.get("cad")) if w.displayed else None)

    rows = w.tree.rows or {}
    parts = [i for i, r in rows.items() if r.get("definition") is not None]
    print("rows", len(rows), "with definition", len(parts))
    print("mesh None among parts", [i for i in parts if rows[i].get("mesh") is None])
    print("view objects", len(w.cad_view.objects) if w.cad_view else None)

    if not w.cad_view or not w.cad_view.objects:
        print("no cad view")
        return
    keep = sorted(w.cad_view.objects)[0]
    w.tree.set_checked({keep})
    app.processEvents()
    w.isolate_btn.click()
    app.processEvents()
    hidden = set(w.cad_view.hidden)
    print("keep", keep, "hidden", sorted(hidden))
    still = [i for i in w.cad_view.objects
             if i != keep and w.cad_view.context.IsDisplayed(w.cad_view.objects[i])]
    print("still displayed and not the island:", sorted(still))
    print("PASS" if not still else "FAIL")

    # the same thing with the parts shown as B-rep (no mesh at all): the state a
    # freshly loaded / unconverted part is in
    w.isolate_btn.click()
    app.processEvents()
    w._cad_scene(w.displayed, "原始网格")
    app.processEvents()
    rows = w.tree.rows or {}
    print("brep: mesh None among parts",
          [i for i, r in rows.items() if r.get("definition") is not None
           and r.get("mesh") is None])
    w.tree.set_checked({keep})
    app.processEvents()
    w.isolate_btn.click()
    app.processEvents()
    still = [i for i in w.cad_view.objects
             if i != keep and w.cad_view.context.IsDisplayed(w.cad_view.objects[i])]
    print("brep: hidden", sorted(w.cad_view.hidden))
    print("brep: still displayed and not the island:", sorted(still))
    print("BREP PASS" if not still else "BREP FAIL")


if __name__ == "__main__":
    main()

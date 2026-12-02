"""Scratch: 大装配体上孤立一个部件，看还有什么留在视口里。

    python tests/_scratch/isolate_big_probe.py [mode] [part_index]
"""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

import fblib as fb  # noqa: E402

BIG = Path("D:/三库/开发库/Moi工具/ForgeBridge_0.10.0_Windows_x64_Runtime_Source/STP转换器/USSnathonjames01assem.STEP")


def pump(app, cond, timeout=900):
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
    out = {"objects": [], "lines": []}
    for i, obj in view.objects.items():
        try:
            if view.context.IsDisplayed(obj):
                out["objects"].append(i)
        except Exception:
            pass
    for i, held in view.lines.items():
        try:
            if held[0].IsDisplayed():
                out["lines"].append(i)
        except Exception:
            pass
    return out


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "网格"
    want = int(sys.argv[2]) if len(sys.argv) > 2 else -1
    from PySide6.QtWidgets import QApplication
    import forgebridge.gui as gui

    app = QApplication.instance() or QApplication([])
    root, home = fb.fresh_run("isolate-big")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    (root / "out").mkdir(exist_ok=True)
    w = gui.Window()
    w.show()
    app.processEvents()
    w.folder.setText(str(root / "out"))
    w.add_files([str(BIG)])
    ok = pump(app, lambda: w.displayed is not None and w.proc is None)
    print("loaded", ok, "status", w.status.text())
    rows = w.tree.rows or {}
    parts = [i for i, r in rows.items() if r.get("definition") is not None]
    print("rows", len(rows), "parts", len(parts))
    if not w.cad_view:
        print("no cad view")
        return
    view = w.cad_view
    w.display_mode.setCurrentText(mode)
    w._display_mode(mode)
    app.processEvents()
    print("view objects", len(view.objects), "mode", view.mode, "hidden", sorted(view.hidden)[:8],
          "reduced", len(view.reduced))
    print("drawn before", {k: len(v) for k, v in drawn(view).items()})

    keep = parts[want] if 0 <= want < len(parts) else parts[0]
    w.tree.set_checked({keep})
    app.processEvents()
    w.isolate_btn.click()
    app.processEvents()
    got = drawn(view)
    print("keep", keep, "hidden count", len(view.hidden))
    print("drawn after", {k: len(v) for k, v in got.items()})
    extra = sorted(set(got["objects"] + got["lines"]) - {keep})
    print("STILL DRAWN", len(extra), extra[:20])
    print("BIG PASS" if not extra else "BIG FAIL")


if __name__ == "__main__":
    main()

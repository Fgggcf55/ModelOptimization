"""Scratch: 转换完成（有 mesh）后，网格显示方式下孤立，别的件还亮着吗？

    python tests/_scratch/isolate_mesh_probe.py [mode]

mode: 网格 (default) / 实体 / 网格＋实体
"""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

import fblib as fb  # noqa: E402


def pump(app, cond, timeout=240):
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


def _safe(fn, arg):
    try:
        return bool(fn(arg))
    except Exception:
        return False


def _structures(view):
    """Every graphic structure the viewer is drawing, highlights included."""
    try:
        got = view.viewer.StructureManager().DisplayedStructures()
    except Exception as exc:
        return "err " + str(exc)
    out = []
    for s in got:
        try:
            out.append((s.Size() if hasattr(s, "Size") else -1, s.IsDisplayed()))
        except Exception:
            out.append((-1, None))
    return len(out), sum(1 for _, d in out if d)


def displayed(view):
    """What the viewer is actually drawing right now."""
    ctx = view.context
    out = {"objects": [], "lines": []}
    for i, obj in view.objects.items():
        try:
            if ctx.IsDisplayed(obj):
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
    from PySide6.QtWidgets import QApplication
    import forgebridge.gui as gui

    app = QApplication.instance() or QApplication([])
    root, home = fb.fresh_run("isolate-mesh")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    (root / "out").mkdir(exist_ok=True)
    w = gui.Window()
    w.show()
    app.processEvents()
    w.folder.setText(str(root / "out"))
    w.add_files([str(fb.fixture("assembly.step"))])
    ok = pump(app, lambda: w.displayed is not None and w.proc is None)
    rows = w.tree.rows or {}
    parts = [i for i, r in rows.items() if r.get("definition") is not None]
    meshed = [i for i in parts if rows[i].get("mesh") is not None]
    print("loaded", ok, "parts", len(parts), "meshed", len(meshed))

    # Convert every part so the CAD scene holds mesh presentations, the state
    # that has real 线框 to get rid of.
    w.tree.set_checked(set(parts))
    app.processEvents()
    w.apply_selection()
    ok = pump(app, lambda: w.proc is None and w.displayed and w.displayed.get("revision", 0) >= 1)
    rows = w.tree.rows or {}
    print("applied", ok, "variant rows", [i for i, r in rows.items() if r.get("variant")])
    print("scene objects", sorted((w.cad_view.objects if w.cad_view else {})))

    w.display_mode.setCurrentText(mode)
    w._display_mode(mode)
    app.processEvents()
    view = w.cad_view
    print("view objects", len(view.objects), "hidden now", sorted(view.hidden))
    print("before isolate:", displayed(view))

    keep = meshed[0] if meshed else sorted(view.objects)[0]
    w.tree.set_checked({keep})
    app.processEvents()
    w.isolate_btn.click()
    app.processEvents()
    print("keep", keep, "hidden", sorted(view.hidden))
    got = displayed(view)
    print("after isolate:", got)
    extra = [i for i in got["objects"] + got["lines"] if i != keep]
    print("hilighted after:", sorted(i for i, o in view.objects.items()
                                     if _safe(view.context.IsHilighted, o)))
    print("structures displayed after:", _structures(view))
    print("STILL DRAWN and not the island:", sorted(set(extra)))
    print("MESH PASS" if not extra else "MESH FAIL")


if __name__ == "__main__":
    main()

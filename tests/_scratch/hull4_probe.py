"""Scratch: Hull4 那一件到底发生了什么 —— 载入大装配，只转 Hull4，把报告全打出来。

    python tests/_scratch/hull4_probe.py [name-substring] [ratio]

默认 name-substring=Hull4, ratio=0.01（和用户截图一致）。
"""
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

import fblib as fb  # noqa: E402

BIG = Path("C:/Users/12345/Desktop/USSnathonjames01assem.STEP")


def pump(app, cond, timeout=1800):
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
    want = sys.argv[1] if len(sys.argv) > 1 else "Hull4"
    ratio = float(sys.argv[2]) if len(sys.argv) > 2 else 0.01
    from PySide6.QtWidgets import QApplication
    import forgebridge.gui as gui

    app = QApplication.instance() or QApplication([])
    root, home = fb.fresh_run("hull4")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    (root / "out").mkdir(exist_ok=True)
    w = gui.Window()
    w.show()
    app.processEvents()
    w.folder.setText(str(root / "out"))
    w.add_files([str(BIG)])
    t0 = time.time()
    ok = pump(app, lambda: w.displayed is not None and w.proc is None)
    print("loaded", ok, "in %.0fs" % (time.time() - t0))
    rows = w.tree.rows or {}
    hits = ([int(want)] if want.isdigit() and int(want) in rows else
            [i for i, r in rows.items() if want.lower() in str(r.get("name", "")).lower()])
    print("rows", len(rows), "hits for", want, hits[:6])
    parts = [i for i, r in rows.items() if r.get("definition") is not None]
    print("row keys", sorted(rows[parts[0]]))
    big = sorted(parts, key=lambda i: -(rows[i].get("cad_faces") or 0))[:12]
    print("most cad faces:")
    for i in big:
        print("   faces %4s  row %-3s %-10s src_tri %s" % (
            rows[i].get("cad_faces"), i, rows[i].get("name"), rows[i].get("source_triangles")))
    print("name of row 1", rows[parts[0]].get("name"))
    for i in hits[:3]:
        r = rows[i]
        print("  row", i, {k: r.get(k) for k in
                           ("name", "definition", "cad_faces", "source_triangles",
                            "triangles", "vertices", "variant", "cad_fallback", "reference_span")})
        print("     surface_parameters", json.dumps(r.get("surface_parameters"), ensure_ascii=False)[:400])

    if not hits:
        return
    node = hits[0]
    w.tree.set_checked({node})
    app.processEvents()
    w.retain_ratio.setValue(ratio)
    idx = w.polygon_mode.findData("ngons")
    if idx >= 0:
        w.polygon_mode.setCurrentIndex(idx)
    w.format.setCurrentText("FBX")
    print("edit options", w._edit_options().get(str(node)))
    w.apply_selection()
    ok = pump(app, lambda: w.proc is None and w.displayed and w.displayed.get("revision", 0) >= 1)
    d = w.displayed or {}
    print("applied", ok, "revision", d.get("revision"))
    print("triangles", d.get("triangles"), "vertices", d.get("vertices"))
    print("rules", d.get("rules"))
    print("degraded", d.get("degraded_to_triangles"))
    print("fallbacks", d.get("fallbacks"))

    rec = Path(d.get("project", ""))
    if rec.is_file():
        doc = json.loads(rec.read_text(encoding="utf-8"))
        print("doc keys", sorted(doc))
        for k in ("variants", "rules", "report", "tasks"):
            if k in doc:
                print(k, json.dumps(doc[k], ensure_ascii=False)[:900])

    log = w.log.toPlainText().strip().splitlines()
    print("--- log tail ---")
    for line in log[-25:]:
        print("  ", line)
    print("out dir", root)
    print("store", d.get("store"))
    store = Path(d.get("store", ""))
    if store.is_dir():
        keep = HERE / "hull4_store"
        keep.mkdir(exist_ok=True)
        import shutil
        for f in list(store.glob("*.json")) + list(store.glob("*.glb")):
            try:
                shutil.copyfile(f, keep / f.name)
            except OSError:
                pass
        print("copied", len(list(keep.iterdir())), "files to", keep)


if __name__ == "__main__":
    main()

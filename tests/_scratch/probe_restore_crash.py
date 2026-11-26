"""Reproduce the crash on 恢复原样 (restore) after meshing a part."""
import os
import sys
import time
import traceback
from pathlib import Path

os.environ.pop("QT_QPA_PLATFORM", None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fblib as fb

from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv[:1])
import forgebridge.gui as gui

root, home = fb.fresh_run("restore-crash")
os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
(root / "out").mkdir(exist_ok=True)


def pump(cond, timeout=180.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        try:
            if cond():
                return True
        except Exception:
            traceback.print_exc()
            return False
        time.sleep(0.02)
    return False


w = gui.Window()
w.resize(1200, 800)
w.show()
app.processEvents()
w.folder.setText(str(root / "out"))
w.add_files([str(fb.fixture("plate_holes.step"))])
ok = pump(lambda: w.displayed is not None and w.proc is None)
print("loaded:", ok, (w.displayed or {}).get("nodes"), "view_error:", w.view_error)

node = None
for key, row in w.tree.rows.items():
    if row.get("cad_faces"):
        node = key
        break
print("node:", node)

w.tree.set_checked([node])
w.retain_ratio.setValue(0.10)
idx = w.polygon_mode.findData("ngons")
if idx >= 0:
    w.polygon_mode.setCurrentIndex(idx)
w.format.setCurrentText("FBX")
w.apply_selection()
ok = pump(lambda: w.proc is None and w.displayed["revision"] >= 1)
print("meshed:", ok, "triangles:", w.displayed["triangles"], "rules:", w.displayed["rules"])

print("--- clicking 恢复原样 ---")
try:
    w.tree.set_checked([node])
    w.restore_btn.click()
    ok = pump(lambda: w.proc is None and w.displayed["triangles"] == 0, timeout=120)
    print("restored:", ok, "triangles:", w.displayed["triangles"],
          "rules:", w.displayed["rules"], "error:", w.last_error)
except Exception:
    traceback.print_exc()
print("still alive; log tail:")
print(w.log.toPlainText()[-1200:])
try:
    w.close()
except Exception:
    traceback.print_exc()

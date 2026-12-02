"""Screenshot MoI's mesh-options dialog (Angle / Distance) while it is open."""
import ctypes
import ctypes.wintypes as wt
import os
import struct
import subprocess
import time

MOI_DIR = r"D:\Program Files\MoI 5.0 beta Jul-31-2024"
STARTUP = os.path.join(os.environ["APPDATA"], "Moi", "startup")
DST = "D:/moi_capture/_oracle/_dlg3.obj"
OUT = "D:/moi_capture/_oracle/_dialog.bmp"

BODY = """var gd = moi.geometryDatabase;
try { gd.fileNew(); } catch(e){}
try { gd.open('D:/moi_capture/_oracle/hull4.stp'); } catch(e){}
try { var o = gd.getObjects(); gd.deselectAll(); for (var i=0;i<o.length;i++){ o.item(i).selected = true; } gd.fileExport('%s'); } catch(e){}
try { moi.command.done(); } catch(e){}
""" % DST


def main():
    open(os.path.join(STARTUP, "MoIStartup.js"), "w", encoding="utf-8-sig", newline="\n").write(BODY)
    proc = subprocess.Popen([os.path.join(MOI_DIR, "MoI.exe")], cwd=MOI_DIR)
    u = ctypes.windll.user32
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    found = []

    def visit(h, _):
        pid = ctypes.c_ulong()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value != proc.pid or not u.IsWindowVisible(h):
            return True
        n = u.GetWindowTextLengthW(h)
        b = ctypes.create_unicode_buffer(n + 1)
        u.GetWindowTextW(h, b, n + 1)
        if b.value == "网格选项":
            found.append(h)
        return True

    for _ in range(60):
        time.sleep(0.5)
        found.clear()
        u.EnumWindows(proto(visit), 0)
        if found:
            break
    print("hwnd", found, flush=True)
    if not found:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/F"], capture_output=True)
        return
    time.sleep(1.0)
    hwnd = found[0]
    rect = wt.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    g = ctypes.windll.gdi32
    hdc = u.GetWindowDC(hwnd)
    mem = g.CreateCompatibleDC(hdc)
    bmp = g.CreateCompatibleBitmap(hdc, w, h)
    g.SelectObject(mem, bmp)
    g.BitBlt(mem, 0, 0, w, h, hdc, 0, 0, 0x00CC0020)

    class BI(ctypes.Structure):
        _fields_ = [("s", wt.DWORD), ("w", wt.LONG), ("h", wt.LONG), ("p", wt.WORD),
                    ("b", wt.WORD), ("c", wt.DWORD), ("si", wt.DWORD), ("x", wt.LONG),
                    ("y", wt.LONG), ("cu", wt.DWORD), ("ci", wt.DWORD)]

    bi = BI(ctypes.sizeof(BI), w, h, 1, 24, 0, w * h * 3, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 3)
    g.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
    stride = (w * 3 + 3) & ~3
    pad = b"\x00" * (stride - w * 3)
    rows = [buf.raw[i * w * 3:(i + 1) * w * 3] + pad for i in range(h)]
    with open(OUT, "wb") as f:
        f.write(b"BM" + struct.pack("<IHHI", 54 + stride * h, 0, 0, 54))
        f.write(struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, stride * h, 2835, 2835, 0, 0))
        f.write(b"".join(reversed(rows)))
    print("wrote", OUT, os.path.getsize(OUT), w, h, flush=True)
    subprocess.run(["taskkill", "/PID", str(proc.pid), "/F"], capture_output=True)


if __name__ == "__main__":
    main()

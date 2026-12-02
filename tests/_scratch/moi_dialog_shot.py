"""Screenshot MoI's 网格选项 dialog so its Angle/Distance can be read."""
import ctypes
import ctypes.wintypes as wt
import os
import shutil
import struct
import subprocess
import time

MOI_DIR = r"D:/Program Files/MoI 5.0 beta Jul-31-2024"
STARTUP = os.path.join(os.environ["APPDATA"], "Moi", "startup")
SRC = "D:/moi_capture/_oracle/hull4.stp"
DST = "D:/moi_capture/_oracle/_dlg.obj"
OUT = "D:/moi_capture/_oracle/_dialog.bmp"

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32


def grab(hwnd, path):
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    hdc = user32.GetWindowDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mem, bmp)
    gdi32.BitBlt(mem, 0, 0, w, h, hdc, 0, 0, 0x00CC0020)
    class BI(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                    ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                    ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                    ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]
    bi = BI(ctypes.sizeof(BI), w, h, 1, 24, 0, w * h * 3, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 3)
    gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
    stride = (w * 3 + 3) & ~3
    pad = b"\x00" * (stride - w * 3)
    rows = [buf.raw[i * w * 3:(i + 1) * w * 3] + pad for i in range(h)]
    with open(path, "wb") as f:
        f.write(b"BM" + struct.pack("<IHHI", 54 + stride * h, 0, 0, 54))
        f.write(struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, stride * h, 2835, 2835, 0, 0))
        f.write(b"".join(reversed(rows)))
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(hwnd, hdc)
    print("shot", w, h, path)


for name in ("MoIStartup.js", "_startup.js", "startup.js"):
    p = os.path.join(STARTUP, name)
    if os.path.exists(p):
        shutil.copy2(p, p + ".shot-bak")
body = """var gd = moi.geometryDatabase;
try { gd.fileNew(); } catch(e){}
try { gd.open('%s'); } catch(e){}
try { var o = gd.getObjects(); gd.deselectAll(); for (var i=0;i<o.length;i++){ o.item(i).selected = true; } gd.fileExport('%s'); } catch(e){}
try { moi.command.done(); } catch(e){}
""" % (SRC, DST)
open(os.path.join(STARTUP, "MoIStartup.js"), "w", encoding="utf-8-sig", newline="\n").write(body)
for name in ("_startup.js", "startup.js"):
    open(os.path.join(STARTUP, name), "w", encoding="utf-8-sig", newline="\n").write("// off\n")

proc = subprocess.Popen([os.path.join(MOI_DIR, "MoI.exe")], cwd=MOI_DIR)
proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
deadline = time.time() + 120
shot = False
while time.time() < deadline:
    hit = []
    def visit(h, _):
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value != proc.pid or not user32.IsWindowVisible(h):
            return True
        n = user32.GetWindowTextLengthW(h)
        b = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(h, b, n + 1)
        if b.value == "网格选项":
            hit.append(h)
        return True
    user32.EnumWindows(proto(visit), 0)
    if hit and not shot:
        time.sleep(0.8)
        grab(hit[0], OUT)
        shot = True
        break
    time.sleep(0.4)
subprocess.run(["taskkill", "/PID", str(proc.pid), "/F"], capture_output=True)
for name in ("MoIStartup.js", "_startup.js", "startup.js"):
    p = os.path.join(STARTUP, name)
    if os.path.exists(p + ".shot-bak"):
        shutil.move(p + ".shot-bak", p)

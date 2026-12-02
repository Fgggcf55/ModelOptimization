"""MoI oracle with its own profile: never touches the running MoI instances.

Same trick as moi_oracle2 (a startup script in %APPDATA%/Moi/startup), but the
child gets a private APPDATA so it cannot read or overwrite the user's settings,
and only that child PID is closed at the end.

    python tests/_scratch/moi_oracle3.py in.stp out.obj [timeout_s]
"""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time

MOI_DIR = r"D:/Program Files/MoI 5.0 beta Jul-31-2024"
MOI = os.path.join(MOI_DIR, "MoI.exe")

TEMPLATE = """var gd = moi.geometryDatabase;
try {{ gd.fileNew(); }} catch(e){{}}
try {{ gd.open('{src}'); }} catch(e){{}}
try {{
    var o = gd.getObjects(); gd.deselectAll();
    for (var i=0;i<o.length;i++){{ o.item(i).selected = true; }}
    gd.fileExport('{dst}');
}} catch(e){{}}
try {{ moi.command.done(); }} catch(e){{}}
"""


def _buttons(user32, parent):
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    out = []

    def visit(handle, _):
        length = user32.GetWindowTextLengthW(handle)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(handle, buf, length + 1)
        out.append((handle, buf.value))
        return True

    user32.EnumChildWindows(parent, proto(visit), 0)
    return out


def dismiss_mesh_dialog(pid, user32):
    hit = []

    def visit(handle, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value != pid or not user32.IsWindowVisible(handle):
            return True
        length = user32.GetWindowTextLengthW(handle)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(handle, buf, length + 1)
        if buf.value in ("网格选项", "Mesh Options", "Mesh options"):
            hit.append(handle)
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(visit), 0)
    if not hit:
        return False
    handle = hit[0]
    # The mesh dialog is Qt, not a native dialog: its buttons are not child
    # windows, so BM_CLICK never lands.  A posted Enter does.
    user32.PostMessageW(handle, 0x0100, 0x0D, 0)   # WM_KEYDOWN VK_RETURN
    time.sleep(0.05)
    user32.PostMessageW(handle, 0x0101, 0x0D, 0)   # WM_KEYUP   VK_RETURN
    time.sleep(0.3)
    for child, text in _buttons(user32, handle):
        if text.strip() in ("确定", "OK", "&OK"):
            user32.PostMessageW(child, 0x00F5, 0, 0)   # BM_CLICK
            time.sleep(0.2)
            break
    return True


def run(src, dst, timeout):
    src = os.path.abspath(src).replace("\\", "/")
    dst = os.path.abspath(dst).replace("\\", "/")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        os.remove(dst)
    profile = tempfile.mkdtemp(prefix="moiprofile-")
    startup = os.path.join(profile, "Moi", "startup")
    os.makedirs(startup, exist_ok=True)
    with open(os.path.join(startup, "MoIStartup.js"), "w", encoding="utf-8-sig", newline="\n") as h:
        h.write(TEMPLATE.format(src=src, dst=dst))
    with open(os.path.join(profile, "Moi", "moi.ini"), "w", encoding="utf-8", newline="\n") as h:
        h.write("[Mesh Export]\nOutputType=ngons\n")
        angle = os.environ.get("FB_MOI_ANGLE")
        if angle:
            # The meshing angle MoI itself would use.  Written into this child's
            # private profile, so the user's own moI.ini is never touched.
            h.write("Angle=%s\n" % angle)

    env = os.environ.copy()
    env["APPDATA"] = profile
    env["LOCALAPPDATA"] = profile
    proc = subprocess.Popen([MOI], cwd=MOI_DIR, env=env)
    user32 = ctypes.windll.user32
    deadline = time.time() + timeout
    ok = False
    while time.time() < deadline:
        if os.path.exists(dst) and os.path.getsize(dst) > 0:
            time.sleep(2.0)
            ok = os.path.getsize(dst) > 0
            break
        if proc.poll() is not None:
            break
        dismiss_mesh_dialog(proc.pid, user32)
        time.sleep(0.5)
    subprocess.run(["taskkill", "/PID", str(proc.pid), "/F"], capture_output=True)
    size = os.path.getsize(dst) if os.path.exists(dst) else 0
    print(("OK   " if ok else "FAIL ") + "%s %dB" % (os.path.basename(dst), size))
    shutil.rmtree(profile, ignore_errors=True)
    return ok


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    limit = float(sys.argv[3]) if len(sys.argv) > 3 else 180.0
    run(sys.argv[1], sys.argv[2], limit)

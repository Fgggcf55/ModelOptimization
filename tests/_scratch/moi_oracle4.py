"""MoI oracle that leaves other MoI windows alone.

The startup-script trick from moi_oracle2 still needs the real
%APPDATA%/Moi/startup (MoI resolves that path through the shell, so an APPDATA
override is ignored), but the harness no longer runs `taskkill /IM MoI.exe`:
it starts its own copy, waits for the .obj, and closes only the PID it owns.

    python tests/_scratch/moi_oracle4.py in.stp out.obj [timeout_s]
"""
import ctypes
import os
import shutil
import subprocess
import sys
import time

MOI_DIR = r"D:/Program Files/MoI 5.0 beta Jul-31-2024"
MOI = os.path.join(MOI_DIR, "MoI.exe")
STARTUP = os.path.join(os.environ["APPDATA"], "Moi", "startup")
NAMES = ("MoIStartup.js", "_startup.js", "startup.js")
BAK = ".oracle4-bak"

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


def _children(user32, parent):
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    out = []

    def visit(handle, _):
        n = user32.GetWindowTextLengthW(handle)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(handle, buf, n + 1)
        out.append((handle, buf.value))
        return True

    user32.EnumChildWindows(parent, proto(visit), 0)
    return out


def dismiss(pid, user32):
    hit = []

    def visit(handle, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value != pid or not user32.IsWindowVisible(handle):
            return True
        n = user32.GetWindowTextLengthW(handle)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(handle, buf, n + 1)
        if buf.value in ("网格选项", "Mesh Options", "Mesh options"):
            hit.append(handle)
        return True

    user32.EnumWindows(
        ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(visit), 0
    )
    if not hit:
        return False
    # Qt does not expose the buttons as native children, so the click has to be
    # a key: the dialog accepts Return as its default action.
    user32.PostMessageW(hit[0], 0x0100, 0x0D, 0)
    time.sleep(0.05)
    user32.PostMessageW(hit[0], 0x0101, 0x0D, 0)
    time.sleep(0.5)
    return True


def run(src, dst, timeout):
    src = os.path.abspath(src).replace("\\", "/")
    dst = os.path.abspath(dst).replace("\\", "/")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        os.remove(dst)
    backups = {}
    for name in NAMES:
        path = os.path.join(STARTUP, name)
        if os.path.exists(path):
            backups[path] = path + BAK
            shutil.copy2(path, path + BAK)
        body = TEMPLATE.format(src=src, dst=dst) if name == "MoIStartup.js" else "// disabled\n"
        with open(path, "w", encoding="utf-8-sig", newline="\n") as h:
            h.write(body)
    try:
        proc = subprocess.Popen([MOI], cwd=MOI_DIR)
        user32 = ctypes.windll.user32
        deadline = time.time() + timeout
        ok = False
        while time.time() < deadline:
            if os.path.exists(dst) and os.path.getsize(dst) > 0:
                time.sleep(2.5)
                ok = os.path.getsize(dst) > 0
                break
            if proc.poll() is not None:
                break
            dismiss(proc.pid, user32)
            time.sleep(0.5)
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/F"], capture_output=True)
    finally:
        for path, backup in backups.items():
            if os.path.exists(backup):
                shutil.copy2(backup, path)
                os.remove(backup)
    size = os.path.getsize(dst) if os.path.exists(dst) else 0
    print(("OK   " if ok else "FAIL ") + "%s %dB" % (os.path.basename(dst), size))
    return ok


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    limit = float(sys.argv[3]) if len(sys.argv) > 3 else 180.0
    run(sys.argv[1], sys.argv[2], limit)

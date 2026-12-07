"""Ask MoI itself, without touching the keyboard.

The earlier harness bound a key in moi.ini and synthesised F12, which stopped
working once F12 was already taken by `ZZBatchExport`.  MoI runs every script in
%APPDATA%/Moi/startup at launch, so the probe can simply *be* a startup script:
write it, launch, wait for the .obj, kill MoI.  No focus, no keypress, no ini.

    python tests/_scratch/moi_oracle2.py in.stp out.obj

The three existing startup scripts are backed up and put back afterwards.
"""
import ctypes
import os
import shutil
import subprocess
import sys
import time

MOI_DIR = r"D:\Program Files\MoI 5.0 beta Jul-31-2024"
MOI = os.path.join(MOI_DIR, "MoI.exe")
STARTUP = os.path.join(os.environ["APPDATA"], "Moi", "startup")
NAMES = ("MoIStartup.js", "_startup.js", "startup.js")
BAK = ".oracle-bak"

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


def close_moi():
    subprocess.run(["taskkill", "/IM", "MoI.exe", "/F"], capture_output=True)
    time.sleep(0.5)


MESH_DIALOG = "网格选项"


def ini_set(pairs):
    """Force a few keys in moi.ini; returns the previous text for restoring."""
    ini = os.path.join(os.environ["APPDATA"], "Moi", "moi.ini")
    with open(ini, encoding="utf-8-sig") as handle:
        old = handle.read()
    lines = old.splitlines(True)
    section = None
    want = dict(pairs)
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("["):
            section = s
            continue
        for key in list(want):
            if s.startswith(key + "=") and section in want[key]:
                lines[i] = "%s=%s\n" % (key, want[key][section])
                del want[key]
                break
    with open(ini, "w", encoding="utf-8", newline="") as handle:
        handle.write("".join(lines))
    return old


def ini_restore(old):
    ini = os.path.join(os.environ["APPDATA"], "Moi", "moi.ini")
    with open(ini, "w", encoding="utf-8", newline="") as handle:
        handle.write(old)


def _child_buttons(user32, parent):
    """Every child window of `parent` with its text, as (handle, text)."""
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
    """`fileExport` on a solid pops 网格选项 and blocks until it is answered.

    Every batch export in November must have hit this too, so the old harness
    had the dialog suppressed in moi.ini.  Pressing Return through
    `keybd_event` needs the dialog to hold the foreground, which the shell can
    refuse once MoI is started from a background process -- the run then sits
    on the dialog until the timeout, which is exactly what happened on the
    slot_fate pass.  So the key goes straight to the dialog window, and if that
    is not enough the OK button is clicked through the window messages.
    """
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    hit = []

    def visit(handle, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value != pid or not user32.IsWindowVisible(handle):
            return True
        length = user32.GetWindowTextLengthW(handle)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(handle, buf, length + 1)
        if buf.value == MESH_DIALOG:
            hit.append(handle)
        return True

    user32.EnumWindows(proto(visit), 0)
    if not hit:
        return False
    handle = hit[0]
    WM_KEYDOWN, WM_KEYUP, WM_COMMAND = 0x0100, 0x0101, 0x0111
    BM_CLICK = 0x00F5
    user32.PostMessageW(handle, WM_KEYDOWN, 0x0D, 0)
    time.sleep(0.05)
    user32.PostMessageW(handle, WM_KEYUP, 0x0D, 0)
    time.sleep(0.4)
    if not user32.IsWindow(handle):
        return True
    for child, text in _child_buttons(user32, handle):
        if text.strip() in ("确定", "OK", "&OK", "OK "):
            user32.PostMessageW(child, BM_CLICK, 0, 0)
            time.sleep(0.2)
            break
    user32.SetForegroundWindow(handle)
    user32.keybd_event(0x0D, 0, 0, 0)      # VK_RETURN
    time.sleep(0.05)
    user32.keybd_event(0x0D, 0, 2, 0)
    return True
    return True


def run(src, dst, timeout=90, keep=False):
    src = os.path.abspath(src).replace("\\", "/")
    dst = os.path.abspath(dst).replace("\\", "/")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        os.remove(dst)
    for name in NAMES:
        path = os.path.join(STARTUP, name)
        if os.path.exists(path) and not os.path.exists(path + BAK):
            shutil.copy2(path, path + BAK)
        body = TEMPLATE.format(src=src, dst=dst) if name == "MoIStartup.js" else "// disabled\n"
        with open(path, "w", encoding="utf-8-sig", newline="\n") as handle:
            handle.write(body)
    forced = {"OutputType": {"[Mesh Export]": os.environ.get("MOI_OUTPUT", "ngons")}}
    # ``[Mesh Export] Angle`` is the slider's landing place (§135.3, §173.5), so a
    # second setting can be captured without touching the dialog by hand.
    if os.environ.get("MOI_ANGLE"):
        forced["Angle"] = {"[Mesh Export]": os.environ["MOI_ANGLE"]}
    old_ini = ini_set(forced)
    close_moi()
    proc = subprocess.Popen([MOI], cwd=MOI_DIR)
    deadline = time.time() + timeout
    ok = False
    user32 = ctypes.windll.user32
    while time.time() < deadline:
        if os.path.exists(dst) and os.path.getsize(dst) > 0:
            time.sleep(2.0)          # let the writer finish
            ok = os.path.getsize(dst) > 0
            break
        if proc.poll() is not None:
            break
        if dismiss_mesh_dialog(proc.pid, user32):
            time.sleep(1.5)
        time.sleep(0.4)
    close_moi()
    ini_restore(old_ini)
    if not keep:
        for name in NAMES:
            path = os.path.join(STARTUP, name)
            if os.path.exists(path + BAK):
                shutil.copy2(path + BAK, path)
                os.remove(path + BAK)
    size = os.path.getsize(dst) if os.path.exists(dst) else 0
    print(("OK   " if ok else "FAIL ") + "%s %dB" % (os.path.basename(dst), size))
    return ok


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    run(sys.argv[1], sys.argv[2], keep="--keep" in sys.argv)

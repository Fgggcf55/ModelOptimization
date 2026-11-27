"""Query MoI as a black-box oracle.

MoI has no CLI, but moi.ini lets any key run an inline JS snippet.  We bind F12
to a one-line probe (open STEP, select all, export OBJ), launch MoI, press the
key, then close MoI again.  That gives a fully automated loop for reverse
engineering its tessellation by experiment.
"""

import ctypes
import os
import shutil
import subprocess
import sys
import time

MOI_DIR = r"D:\Program Files\MoI 5.0 beta Jul-31-2024"
MOI = os.path.join(MOI_DIR, "MoI.exe")
INI = os.path.join(os.environ["APPDATA"], "Moi", "moi.ini")
BACKUP = INI + ".forgebridge-oracle"

user32 = ctypes.windll.user32


def close_moi():
    subprocess.run(["taskkill", "/IM", "MoI.exe", "/F"], capture_output=True)
    time.sleep(0.5)


def probe_script(step_path, obj_path):
    step = step_path.replace("\\", "/")
    obj = obj_path.replace("\\", "/")
    return (
        "var g=moi.geometryDatabase;"
        "try{g.fileNew();}catch(e){}"
        f"try{{g.open('{step}');}}catch(e){{}}"
        "var o=g.getObjects();g.deselectAll();"
        "for(var i=0;i<o.length;i++){o.item(i).selected=true;}"
        f"try{{g.fileExport('{obj}');}}catch(e){{}}"
    )


def install_shortcut(code):
    if not os.path.exists(BACKUP):
        shutil.copy2(INI, BACKUP)
    with open(BACKUP, encoding="utf-8-sig") as handle:
        lines = handle.readlines()
    out = []
    inside = False
    done = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("["):
            if inside and not done:
                out.append("F12=script:" + code + "\n")
                done = True
            inside = stripped == "[Shortcut Keys]"
        if inside and stripped.startswith("F12="):
            continue
        out.append(line)
    if inside and not done:
        out.append("F12=script:" + code + "\n")
    with open(INI, "w", encoding="utf-8-sig", newline="") as handle:
        handle.writelines(out)


def press_f12(pid):
    hwnd = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def visit(handle, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(handle):
            length = user32.GetWindowTextLengthW(handle)
            if length:
                hwnd.append(handle)
        return True

    user32.EnumWindows(proto(visit), 0)
    if not hwnd:
        return False
    handle = hwnd[0]
    user32.ShowWindow(handle, 9)  # SW_RESTORE
    user32.SetForegroundWindow(handle)
    time.sleep(0.6)
    user32.keybd_event(0x7B, 0, 0, 0)  # VK_F12
    time.sleep(0.05)
    user32.keybd_event(0x7B, 0, 2, 0)
    return True


def run(step_path, obj_path, timeout=60):
    close_moi()
    install_shortcut(probe_script(step_path, obj_path))
    if os.path.exists(obj_path):
        os.remove(obj_path)
    proc = subprocess.Popen([MOI], cwd=MOI_DIR)
    deadline = time.time() + timeout
    sent = False
    while time.time() < deadline:
        if not sent and time.time() > deadline - timeout + 8:
            sent = press_f12(proc.pid)
        if os.path.exists(obj_path) and os.path.getsize(obj_path) > 0:
            time.sleep(1.2)
            break
        time.sleep(0.4)
    close_moi()
    if os.path.exists(BACKUP):
        shutil.copy2(BACKUP, INI)
    ok = os.path.exists(obj_path) and os.path.getsize(obj_path) > 0
    size = os.path.getsize(obj_path) if ok else 0
    print(("OK   " if ok else "FAIL ") + f"{os.path.basename(obj_path)} {size}B sent={sent}")
    return ok


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])

"""Capture one MoI export with the NMTLib hook already attached.

`moi_oracle2.py` launches MoI and waits for the .obj; that is enough to collect a
reference mesh but not to see *how* it was built, because the process is already
running by the time anything could attach.  This drives the same export through
`frida.spawn`, so the four hook points are in place before MoI executes a single
instruction, and the dialog/ini handling is the one that already works.

    D:\\工具\\frida-env\\Scripts\\python.exe tools/moi_drive.py ^
        --src D:/moi_capture/_oracle/hull4.stp ^
        --dst tests/_scratch/_out/hull4_frida_12.obj --angle 12

What it guarantees:
  * `%APPDATA%\\Moi\\startup` and `moi.ini` are backed up and restored, including
    on failure, and a backup suffix distinct from moi_oracle2.py's is used so a
    stale `.oracle-bak` is never mistaken for ours;
  * only the pid it spawned is killed;
  * the export is re-counted and compared with the reference mesh when one is
    named, because a capture that does not reproduce the reference is worthless
    as evidence.
"""
import argparse
import ctypes
import json
import os
import pathlib
import shutil
import sys
import time

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests" / "_scratch"))
sys.path.insert(0, str(REPO / "tools"))

import frida  # noqa: E402

import moi_oracle2 as oracle  # noqa: E402 - reuses the ini + dialog handling
from probe import Collector  # noqa: E402

BAK = ".drive-bak"


def prepare(src, dst, angle):
    """Point MoI's startup script at the export and force the mesh options."""
    src = str(pathlib.Path(src).resolve()).replace("\\", "/")
    dst = str(pathlib.Path(dst).resolve()).replace("\\", "/")
    pathlib.Path(dst).parent.mkdir(parents=True, exist_ok=True)
    if os.path.exists(dst):
        os.remove(dst)
    created = []
    for name in oracle.NAMES:
        path = pathlib.Path(oracle.STARTUP) / name
        existed = path.exists()
        if existed and not pathlib.Path(str(path) + BAK).exists():
            shutil.copy2(path, str(path) + BAK)
        body = oracle.TEMPLATE.format(src=src, dst=dst) if name == "MoIStartup.js" else "// disabled\n"
        path.write_text(body, encoding="utf-8-sig", newline="\n")
        created.append((path, existed))
    forced = {"OutputType": {"[Mesh Export]": "ngons"}}
    if angle:
        # ``[Mesh Export] Angle`` is where the slider lands (sections 135.3, 173.5),
        # so the dialog that fileExport pops is seeded from here.
        forced["Angle"] = {"[Mesh Export]": str(angle)}
    old_ini = oracle.ini_set(forced)
    return dst, old_ini, created


def restore(old_ini, created):
    oracle.ini_restore(old_ini)
    for path, existed in created:
        backup = pathlib.Path(str(path) + BAK)
        if backup.exists():
            shutil.copy2(backup, path)
            backup.unlink()
        elif not existed:
            path.unlink(missing_ok=True)


def obj_faces(path):
    if not pathlib.Path(path).exists():
        return 0, 0
    faces = tris = 0
    with open(path, encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if line.startswith("f "):
                faces += 1
                tris += max(0, len(line.split()) - 3)
    return faces, tris


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", required=True)
    ap.add_argument("--dst", required=True)
    ap.add_argument("--angle", default="12")
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=float, default=300.0)
    ap.add_argument("--reference", help="a known MoI export to check the capture against")
    ns = ap.parse_args()

    dst, old_ini, created = prepare(ns.src, ns.dst, ns.angle)
    pid = None
    ok = False
    collector = None
    session = None
    try:
        pid = frida.spawn(str(oracle.MOI))
        session = frida.attach(pid)
        collector = Collector(session, out=ns.out)
        frida.resume(pid)
        print("# MoI pid %d, src %s -> %s" % (pid, ns.src, dst))
        user32 = ctypes.windll.user32
        deadline = time.time() + ns.timeout
        seen_size = 0
        while time.time() < deadline:
            if os.path.exists(dst) and os.path.getsize(dst) > 0:
                size = os.path.getsize(dst)
                if size == seen_size:
                    ok = True
                    break
                seen_size = size
            if oracle.dismiss_mesh_dialog(pid, user32):
                time.sleep(1.5)
            time.sleep(0.4)
        time.sleep(1.0)
    finally:
        if collector is not None:
            collector.drain()
        # Restore the environment before reporting, whatever happened.
        restore(old_ini, created)
        if session is not None:
            try:
                session.detach()
            except Exception:  # noqa: BLE001
                pass
        if pid is not None:
            try:
                frida.kill(pid)
            except Exception:  # noqa: BLE001
                pass
        if collector is not None:
            collector.close()

    faces, tris = obj_faces(dst)
    print(("OK   " if ok else "FAIL ") + "%s  %d polygons / %d tris" % (ns.dst, faces, tris))
    if ns.reference:
        rfaces, rtris = obj_faces(ns.reference)
        print("     reference %s  %d polygons / %d tris  (%s)"
              % (ns.reference, rfaces, rtris, "match" if (faces, tris) == (rfaces, rtris) else "DIFFERS"))
    # A one-line summary of what the hook saw, so the log does not need opening to
    # know whether the capture is worth analysing.
    counts = {}
    if pathlib.Path(ns.out).exists():
        for line in open(ns.out, encoding="utf-8", errors="ignore"):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            counts[rec.get("kind") + ":" + str(rec.get("tag", ""))] = \
                counts.get(rec.get("kind") + ":" + str(rec.get("tag", "")), 0) + 1
    print("     log %s" % ns.out)
    for key in sorted(counts):
        print("       %-40s %d" % (key, counts[key]))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

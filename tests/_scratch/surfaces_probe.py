"""Scratch: 哪些零件能拿到 CAD 曲面记录（bind 成功），哪些掉回三角面减面。

    python tests/_scratch/surfaces_probe.py [fixture ...]
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

import fblib as fb  # noqa: E402


def main():
    names = sys.argv[1:] or ["box", "cylinder", "sphere", "torus", "cone", "slot",
                             "plate_holes", "shell_box", "fillet_box", "loft",
                             "truncated", "tiny_sphere", "big_box"]
    from forgebridge import cad_source
    from forgebridge.step_scene import prepare_scene

    print("%-12s %8s %8s %8s  %s" % ("fixture", "faces", "tris", "surfaces", "note"))
    for name in names:
        src = fb.fixture(name + ".step")
        if not src.is_file():
            print("%-12s missing" % name)
            continue
        root, home = fb.fresh_run("surfaces-" + name)
        store = root / "store"
        store.mkdir()
        # read_definition keeps a CAD doc per part; baseline wants an .xbf there.
        from forgebridge.cad_source import read_definition, write_definition
        glb = store / "base.glb"
        try:
            from forgebridge.step_scene import prepare_scene
            info = prepare_scene(src, glb, .1, 12., "z", None, {}, lambda *a, **k: None)
            # mirror what the app does: build the part archive, then baseline it
            from forgebridge.cad_source import part_archive  # may not exist
        except Exception as exc:
            print("%-12s prepare failed: %s" % (name, exc))
            continue
        try:
            doc, label = read_definition(src if src.suffix == ".xbf" else glb)
        except Exception:
            pass
        break
    print("this probe needs the xbf path; see app/forgebridge/cad_source.py")


if __name__ == "__main__":
    main()

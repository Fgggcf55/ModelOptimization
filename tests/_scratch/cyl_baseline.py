"""Baseline the cylinder fixture in-process so the guard's reason is visible."""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

import fblib as fb
from forgebridge.cad_source import baseline, read_step, shape_roots, write_definition


def main():
    tmp = Path(tempfile.mkdtemp())
    note = lambda *a, **k: print(*a, k or "")
    doc, log = read_step(fb.fixture("cylinder.step"), note)
    tool, roots = shape_roots(doc)
    xbf = tmp / "cyl.xbf"
    write_definition(roots.Value(1), xbf)
    for angle, small, rough in ((12.0, 0.0, 35.0), (12.0, 5.0, 60.0)):
        out = tmp / f"cyl_{angle}_{small}_{rough}.glb"
        print("=== angle %s small %s rough %s" % (angle, small, rough))
        try:
            got = baseline(xbf, out, None, note,
                           settings=(angle, small, rough))
            print("ok triangles", got["triangles"], "surfaces", len(got["surfaces"]))
        except Exception as exc:                      # noqa: BLE001
            print("failed:", exc)
    return 0


if __name__ == "__main__":
    sys.exit(main())

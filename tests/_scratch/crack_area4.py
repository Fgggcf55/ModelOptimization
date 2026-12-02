"""Do the planar faces whose boundary collapses to a segment have any area on the CAD?

The sampling at 12 deg gives them two points, so they cannot be triangulated from
their samples -- but a 153 mm x 0.2 mm rebate has area and the source covers it.
Measure the face itself (BRepGProp) instead of the sample ring.
"""
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

import forgebridge.cad_cells as cc
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps


def area_of(face):
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, props)
    return abs(props.Mass())


AREAS = []
_orig = cc._plane_mesh


def wrapped(face, reverse, loops, samples):
    out = _orig(face, reverse, loops, samples)
    if len(out[1]) == 0:
        AREAS.append(area_of(face))
    return out


cc._plane_mesh = wrapped


def main():
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    from forgebridge.cad_workspace import part_variant
    import shutil
    import tempfile

    store = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"
    work = Path(tempfile.mkdtemp(prefix="areaprobe-"))
    shutil.copyfile(store / ("%d.xbf" % ident), work / ("%d.xbf" % ident))
    row = dict(definition=ident, name="def%d" % ident, color=None, reference_span=1.0)
    result = part_variant(work, row, dict(ratio=1.0, mode="ngons"),
                          dict(reused=0, computed=0, cad_definitions_read=[]))
    print("def %d: %d skipped faces, route %s"
          % (ident, len(AREAS), "cad" if result.get("surface_parameters") else "fallback"))
    if not AREAS:
        return 0
    zero = [a for a in AREAS if a <= 1e-9]
    live = sorted(a for a in AREAS if a > 1e-9)
    print("zero-area (<=1e-9 mm2): %d   positive: %d   sum of positive %.4f mm2"
          % (len(zero), len(live), sum(live)))
    buckets = Counter()
    for a in live:
        if a < 1e-4:
            buckets["<1e-4"] += 1
        elif a < 1e-2:
            buckets["1e-4..1e-2"] += 1
        elif a < 1.0:
            buckets["1e-2..1"] += 1
        elif a < 100.0:
            buckets["1..100"] += 1
        else:
            buckets["100+"] += 1
    print("positive area buckets:", dict(buckets))
    if live:
        print("positive p50 %.4g p90 %.4g max %.4g" % (live[len(live) // 2],
                                                       live[int(len(live) * 0.9)], live[-1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

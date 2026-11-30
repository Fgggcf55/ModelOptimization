"""Run our model on face 288 of the back panel and compare with MoI's cells.

Face 288 is the 425 x 73.5 plane with 24 openings -- the part this whole exercise
is about.  MoI paves it into 18 cells; the model, with the same fixes that made
plate G match, is run here and its cells are matched against MoI's, box by box.

Both sides are read with cc._plane_uv, so they are already in the same frame and
need no alignment.

    python tests/_scratch/pic288.py
"""
import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402
from OCP.STEPControl import STEPControl_Reader  # noqa: E402

import arc_recursion as ar  # noqa: E402
import first_fit5 as ff  # noqa: E402
import obj_order  # noqa: E402
from forgebridge import cad_cells as cc  # noqa: E402

P04 = "D:/moi_capture/p04.stp"
REF = "D:/moi_capture/batch_rerun/04_后面板.obj"
JSON = "D:/moi_capture/_oracle/pic288.json"


def _r(x):
    return round(float(x), 3)


_MODEL_KEYS = set()


def ref_polys(box, pad=1.5):
    """MoI's ngons on the paved plane, brought into the model's uv frame.

    The export re-orients the part, so the plane's two in-plane axes are matched
    by trying the eight order/sign combinations and keeping the one whose cell
    boxes agree with the model's most often.
    """
    verts, faces = obj_order.read(REF)
    axis = obj_order.normal_axis(verts)
    others = [k for k in range(3) if k != axis]
    levels = {}
    for f in faces:
        levels.setdefault(round(float(np.mean(verts[f, axis])), 3), []).append(f)

    def covered(z):
        total = 0.0
        for f in levels[z]:
            p = verts[f][:, others]
            a = 0.0
            for i in range(len(p)):
                u, v = p[i], p[(i + 1) % len(p)]
                a += u[0] * v[1] - v[0] * u[1]
            total += abs(a) * 0.5
        return total

    level = max(levels, key=covered)
    polys = []
    for f in levels[level]:
        p = verts[f][:, others]
        if np.ptp(p[:, 0]) < 0.5 or np.ptp(p[:, 1]) < 0.5:
            continue
        polys.append(p)
    print("ref plane %s=%.3f: %d ngons" % ("xyz"[axis], level, len(polys)))

    allp = np.vstack(polys)
    mn = allp.min(0)
    best = None
    for swap in (False, True):
        for su in (1, -1):
            for sv in (1, -1):
                got = []
                for p in polys:
                    q = p - mn
                    a, b = (q[:, 1], q[:, 0]) if swap else (q[:, 0], q[:, 1])
                    hi = (a.max(), b.max())
                    aa = a if su > 0 else hi[0] - a
                    bb = b if sv > 0 else hi[1] - b
                    got.append([[_r(aa[i]), _r(bb[i])] for i in range(len(q))])
                # normalise into the box, then count matching cells
                flat = np.asarray([pt for poly in got for pt in poly], float)
                du, dv = box[0] - flat[:, 0].min(), box[2] - flat[:, 1].min()
                got = [[[_r(pt[0] + du), _r(pt[1] + dv)] for pt in poly] for poly in got]
                keys = [box_of(poly) for poly in got]
                hit = sum(1 for k in keys if k in _MODEL_KEYS)
                if best is None or hit > best[0]:
                    best = (hit, swap, su, sv, got)
    hit, swap, su, sv, got = best
    print("best orientation: swap=%s su=%d sv=%d -> %d boxes match"
          % (swap, su, sv, hit))
    return got


def model_cells(regions):
    out = []
    for region in regions:
        rings = sorted(region, key=lambda q: -abs(float(ar.area(q["pts"]))))
        out.append({"pts": [[_r(p[0]), _r(p[1])] for p in rings[0]["pts"]],
                    "holes": [[[_r(p[0]), _r(p[1])] for p in q["pts"]] for q in rings[1:]]})
    return out


def box_of(poly):
    p = np.asarray(poly, float)
    return (round(float(p[:, 0].min()), 1), round(float(p[:, 0].max()), 1),
            round(float(p[:, 1].min()), 1), round(float(p[:, 1].max()), 1))


def main():
    global _MODEL_KEYS
    regions, cuts = ff.run(False)
    cells = model_cells(regions)
    allp = np.vstack([np.asarray(c["pts"], float) for c in cells])
    box = [float(allp[:, 0].min()), float(allp[:, 0].max()),
           float(allp[:, 1].min()), float(allp[:, 1].max())]
    print("model: %d cells, box u %.2f..%.2f  v %.2f..%.2f"
          % (len(cells), box[0], box[1], box[2], box[3]))
    print("cuts : %s" % [("%s%.1f" % (a, p)) for a, p, _ in cuts])

    _MODEL_KEYS = {box_of(c["pts"]) for c in cells}
    ref = ref_polys(box)
    print("ref  : %d polygons" % len(ref))

    mk = _MODEL_KEYS
    rk = [box_of(p) for p in ref]
    hit = sum(1 for k in rk if k in mk)
    print("boxes equal: %d / MoI %d / model %d" % (hit, len(ref), len(cells)))
    for k in rk:
        if k not in mk:
            print("   no twin: u %.1f..%.1f v %.1f..%.1f" % k)

    data = {"part": "04 后面板 · face 288", "box": box,
            "model": cells, "ref": ref,
            "cuts": [("%s%.1f" % (a, p)) for a, p, _ in cuts],
            "stat": {"cells": len(cells), "ref": len(ref), "hit": hit}}
    with open(JSON, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    print("wrote %s" % JSON)


if __name__ == "__main__":
    main()

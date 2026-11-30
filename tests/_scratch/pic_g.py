"""Geometry for one picture: plate G, MoI versus the model, before and after.

Plate G is the first part where the cut order and the cell count both agree with
MoI (x30 then x100, three cells).  This dumps the polygons of all three states --
MoI's reference, the fixed model, and the model with the endpoint check switched
off -- so they can be drawn side by side.

    python tests/_scratch/pic_g.py
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402
from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs  # noqa: E402

import arc_recursion as ar  # noqa: E402
import obj_faces  # noqa: E402
import synth_orders as so  # noqa: E402
import synth_probe  # noqa: E402
from synth_order import CASES  # noqa: E402

KEY = "G"
STP = "D:/moi_capture/_oracle/pic_g.stp"
OBJ = "D:/moi_capture/_oracle/synth_order.obj"   # MoI's own export of plate G
JSON = "D:/moi_capture/_oracle/pic_g.json"

PW, PD, HOLES = CASES[KEY]


def model_polys(regions):
    """One cell = the largest ring of a region; anything else is a hole."""
    out = []
    for region in regions:
        rings = sorted(region, key=lambda q: -abs(float(ar.area(q["pts"]))))
        outer = rings[0]["pts"]
        # the model's u is the plate's z and its v is the plate's x
        cell = {"pts": [[round(float(p[1]), 3), round(float(p[0]), 3)] for p in outer]}
        cell["holes"] = [[[round(float(p[1]), 3), round(float(p[0]), 3)] for p in q["pts"]]
                         for q in rings[1:]]
        out.append(cell)
    return out


def moi_polys(path):
    """The ngons MoI wrote on the plate's own plane, as part coordinates."""
    verts, faces = obj_faces.read(path)
    thin = int(np.argmin(np.ptp(verts, axis=0)))
    others = [a for a in range(3) if a != thin]
    levels = {}
    for k, f in enumerate(faces):
        levels.setdefault(round(float(np.mean(verts[f, thin])), 3), []).append(k)

    def covered(z):
        total = 0.0
        for k in levels[z]:
            p = verts[faces[k]]
            a = 0.0
            for i in range(len(p)):
                u, v = p[i], p[(i + 1) % len(p)]
                a += u[others[0]] * v[others[1]] - v[others[0]] * u[others[1]]
            total += abs(a) * 0.5
        return total

    level = max(levels, key=covered)
    keep = levels[level]
    # the plate's long side (140) is the part's x, the short one (60) its z
    span = {a: float(np.ptp(verts[:, a])) for a in others}
    ax = max(others, key=lambda a: span[a])
    az = [a for a in others if a != ax][0]
    out = []
    for k in keep:
        p = verts[faces[k]]
        out.append({"pts": [[round(float(q[ax]), 3), round(float(q[az]), 3)] for q in p],
                    "n": len(p)})
    print("MoI plane %s=%.3f: %d polygons (axes x=%s z=%s)"
          % ("xyz"[thin], level, len(keep), "xyz"[ax], "xyz"[az]))
    return out


def run_old(path, limit=40):
    """The model before the two fixes: skip ring 0, no endpoint check.

    This is first_fit.py as it stood when plate G gave four cells, the extra one
    cut along a stitch edge that the part does not have.
    """
    regions = [ar.load(0, path=path, pick="most_loops")]
    cuts = []
    for _ in range(limit):
        live = [k for k, r in enumerate(regions) if len(r) > 1 and ar.candidates(r)]
        if not live:
            break
        k = live[0]
        region = regions[k]
        pick = None
        for ri in range(1, len(region)):
            for i, j, e, span, cuttable in ar.runs(region[ri]):
                if not cuttable or not e.get("line"):
                    continue
                d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
                if abs(d[0]) > 1e-6 and abs(d[1]) > 1e-6:
                    continue
                trial = ar.split_region(region, e["mid"], d)
                if trial and len(trial) == 2 and all(trial):
                    pick = (ri, e, d)
                    break
            if pick:
                break
        if pick is None:
            regions.append(regions.pop(k))
            continue
        ri, e, d = pick
        axis = "V" if abs(d[0]) < 1e-6 else "H"
        pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
        left, right = ar.split_region(region, e["mid"], d)
        cuts.append((axis, pos, k, 0, 0, ri))
        regions.pop(k)
        if not left or not right:
            break
        regions.extend([left, right])
    return cuts, regions


def main():
    writer = STEPControl_Writer()
    writer.Transfer(synth_probe.plate(HOLES, PW, PD), STEPControl_AsIs)
    writer.Write(STP)

    so.PRIMAL = True
    cuts_after, regions_after = so.run(STP, "largest")
    cuts_before, regions_before = run_old(STP)

    def shown(cuts):
        return ["%s%.0f" % (a, p) for a, p, _, _, _, _ in cuts]

    print("MoI   : %d polygons" % len(moi_polys(OBJ)))
    print("after : %d cells, cuts %s" % (len(regions_after), shown(cuts_after)))
    print("before: %d cells, cuts %s" % (len(regions_before), shown(cuts_before)))

    data = {
        "part": {"w": PW, "d": PD,
                 "holes": [{"cx": c[0], "cz": c[1], "w": c[2], "h": c[3]} for c in HOLES]},
        "moi": moi_polys(OBJ),
        "after": {"cells": model_polys(regions_after), "cuts": shown(cuts_after)},
        "before": {"cells": model_polys(regions_before), "cuts": shown(cuts_before)},
    }
    with open(JSON, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    print("wrote %s" % JSON)
    for cell in data["after"]["cells"]:
        p = np.asarray(cell["pts"], float)
        print("  after cell x %.1f..%.1f z %.1f..%.1f  %d pts, %d holes"
              % (p[:, 0].min(), p[:, 0].max(), p[:, 1].min(), p[:, 1].max(),
                 len(p), len(cell["holes"])))
    for cell in data["before"]["cells"]:
        p = np.asarray(cell["pts"], float)
        print("  before cell x %.1f..%.1f z %.1f..%.1f  %d pts, %d holes"
              % (p[:, 0].min(), p[:, 0].max(), p[:, 1].min(), p[:, 1].max(),
                 len(p), len(cell["holes"])))


if __name__ == "__main__":
    main()

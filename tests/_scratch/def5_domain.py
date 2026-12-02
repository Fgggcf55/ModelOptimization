"""Do the trim domains of def 5's six bad faces triangulate a valid polygon?

    python tests/_scratch/def5_domain.py 5

Wraps ``_trim_domain``: for each slab it reports the ring's closure gap in uv,
the polygon's signed area, and the triangulation's signed vs absolute area.  A
self-intersecting (or non-closing) domain shows up as signed << absolute.
"""
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))
STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def shoelace(ring):
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def tri_uv_area(uv, tri):
    a = uv[tri[:, 0]]
    b = uv[tri[:, 1]]
    c = uv[tri[:, 2]]
    return 0.5 * ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1])
                  - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1]))


def main():
    from forgebridge import cad_cells

    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    real_trim_domain = cad_cells._trim_domain
    real_trim_mesh = cad_cells._trim_mesh
    state = {"face": None}
    rows = []

    def domain(rings):
        uv, tri = real_trim_domain(rings)
        outer = np.asarray(rings[0], float)
        area = tri_uv_area(np.asarray(uv, float), np.asarray(tri))
        rows.append(dict(
            face=state["face"], rings=len(rings), pts=len(outer),
            gap=float(np.linalg.norm(outer[0] - outer[-1])),
            poly=shoelace(outer), signed=float(area.sum()), absolute=float(np.abs(area).sum()),
            neg=int((area < 0).sum()), ntri=len(tri),
            span=[float(x) for x in np.ptp(outer, axis=0)],
        ))
        return uv, tri

    def trim(surf, bounds, reverse, loops, samples):
        state["face"] = dict(bounds=[float(x) for x in np.ravel(bounds)],
                             loops=len(loops), type=type(surf).__name__)
        before = len(rows)
        out = real_trim_mesh(surf, bounds, reverse, loops, samples)
        mine = rows[before:]
        if mine:
            tot_s = sum(r["signed"] for r in mine)
            tot_a = sum(r["absolute"] for r in mine)
            if tot_a > 0 and (tot_s / tot_a < 0.9 or abs(tot_s) < 0.5 * tot_a):
                print("face %s loops %d bounds %s" % (
                    state["face"]["type"], state["face"]["loops"],
                    np.round(state["face"]["bounds"], 6).tolist()))
                print("   slabs %2d  signed %9.4f  absolute %9.4f  ratio %6.3f  "
                      "neg %3d / %5d tri" % (
                          len(mine), tot_s, tot_a, tot_s / tot_a,
                          sum(r["neg"] for r in mine), out[1].shape[0]))
                for r in sorted(mine, key=lambda q: -abs(q["signed"] - q["absolute"]))[:4]:
                    print("      slab pts %3d gap %.3e poly %8.4f signed %8.4f "
                          "abs %8.4f neg %3d span %s" % (
                              r["pts"], r["gap"], r["poly"], r["signed"], r["absolute"],
                              r["neg"], np.round(r["span"], 4).tolist()))
        return out

    cad_cells._trim_domain = domain
    cad_cells._trim_mesh = trim
    try:
        from forgebridge.cad_workspace import part_variant

        work = Path(tempfile.mkdtemp(prefix=f"D{ident}-"))
        shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
        part_variant(work, dict(definition=ident, name="d", color=None, reference_span=1.0),
                     dict(ratio=1.0, mode="ngons"),
                     dict(reused=0, computed=0, cad_definitions_read=[]))
    finally:
        cad_cells._trim_domain = real_trim_domain
        cad_cells._trim_mesh = real_trim_mesh


if __name__ == "__main__":
    main()

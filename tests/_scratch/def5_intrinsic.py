"""Is the 10.9k mm2 on those six trim faces real surface, or a fold?

    python tests/_scratch/def5_intrinsic.py 5 [x0 y0 z0 x1 y1 z1 ...]

For each trim call it reports the chord area (what the triangles measure), the
intrinsic area (sum of |Su x Sv| * uv-area over the same parameter triangles),
the ratio, and the count of triangles whose normal opposes the face normal.
Also the source mesh inside the same 3D box, for comparison.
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


def chord_area(p, t):
    c = np.asarray(p, dtype=float)[np.asarray(t)]
    n = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])
    return 0.5 * np.linalg.norm(n, axis=1)


def main():
    from forgebridge import cad_cells

    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    calls, grab = [], {}
    real = cad_cells._trim_mesh
    real_agree = cad_cells._connectivity_agrees

    def wrap(surf, bounds, reverse, loops, samples):
        p, t, n = real(surf, bounds, reverse, loops, samples)
        tri = np.asarray(t)
        a1 = chord_area(p, tri)
        # parameter triangles: re-derive them by projecting the vertices back.
        from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf

        srf = surf.Surface().Surface()
        u0, u1, v0, v1 = (float(b) for b in bounds)
        uv = []
        for q in np.asarray(p, float):
            probe = GeomAPI_ProjectPointOnSurf(cad_cells.gp_Pnt(*map(float, q)), srf, u0, u1, v0, v1)
            if not probe.NbPoints():
                uv.append([u0, v0])
            else:
                uv.append(list(probe.NearestPoint().Coord()))
                uu, vv = probe.LowerDistanceParameters()
                uv[-1] = [uu, vv]
        uv = np.asarray(uv, float)
        mids = uv[tri].mean(1)
        span = float(np.ptp(uv, axis=0).max())
        d = 1e-3 * max(span, 1e-6)
        scale = np.zeros(len(tri))
        for i, (u, v) in enumerate(mids):
            du = np.asarray(surf.Value(u + d, v).Coord()) - np.asarray(surf.Value(u - d, v).Coord())
            dv = np.asarray(surf.Value(u, v + d).Coord()) - np.asarray(surf.Value(u, v - d).Coord())
            scale[i] = np.linalg.norm(np.cross(du, dv)) / (4 * d * d)
        uv_area = 0.5 * np.abs(
            (uv[tri[:, 1], 0] - uv[tri[:, 0], 0]) * (uv[tri[:, 2], 1] - uv[tri[:, 0], 1])
            - (uv[tri[:, 2], 0] - uv[tri[:, 0], 0]) * (uv[tri[:, 1], 1] - uv[tri[:, 0], 1]))
        lo = np.min(np.asarray(p, float), axis=0)
        hi = np.max(np.asarray(p, float), axis=0)
        calls.append(dict(ntri=len(t), chord=float(a1.sum()),
                          intrinsic=float((scale * uv_area).sum()),
                          uv_area=float(uv_area.sum()),
                          lo=lo, hi=hi,
                          centre=((a1[:, None] * np.asarray(p, float)[tri].mean(1)).sum(0)
                                  / max(a1.sum(), 1e-30)),
                          scale=float(scale.max())))
        return p, t, n

    def agree(source, triangles, p, t, angle=12.0):
        grab.setdefault("src", np.asarray(source, float))
        grab.setdefault("st", np.asarray(triangles))
        return True, ""

    cad_cells._trim_mesh = wrap
    cad_cells._connectivity_agrees = agree
    try:
        from forgebridge.cad_workspace import part_variant

        work = Path(tempfile.mkdtemp(prefix=f"I{ident}-"))
        shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
        part_variant(work, dict(definition=ident, name="d", color=None, reference_span=1.0),
                     dict(ratio=1.0, mode="ngons"),
                     dict(reused=0, computed=0, cad_definitions_read=[]))
    finally:
        cad_cells._trim_mesh = real
        cad_cells._connectivity_agrees = real_agree

    src, st = grab.get("src"), grab.get("st")
    if src is not None:
        print("source bbox %s .. %s, %d tri" % (
            np.array2string(src.min(0), precision=2),
            np.array2string(src.max(0), precision=2), len(st)))
        if float(src.max()) < 10.0:
            src = src * 1000.0
            print("  (source scaled to mm)")
    print("%-5s %6s %10s %10s %7s %9s %9s  %s" %
          ("#", "tris", "chord", "intrinsic", "ratio", "uv area", "max|SuxSv|", "centre"))
    for i, c in enumerate(calls):
        if c["chord"] < 5000.0:
            continue
        print("%-5d %6d %10.1f %10.1f %7.3f %9.4f %9.1f  %s" % (
            i, c["ntri"], c["chord"], c["intrinsic"], c["chord"] / max(c["intrinsic"], 1e-9),
            c["uv_area"], c["scale"], np.array2string(c["centre"], precision=1)))
        if src is None:
            continue
        pad = 1.0
        lo, hi = c["lo"] - pad, c["hi"] + pad
        c0 = src[st].mean(1)
        sel = np.all((c0 >= lo) & (c0 <= hi), axis=1)
        if sel.any():
            a1 = chord_area(src, st[sel])
            print("        source in box: %5d tri, area %9.1f" % (int(sel.sum()), float(a1.sum())))
        else:
            print("        source in box: 0 tri")


if __name__ == "__main__":
    main()

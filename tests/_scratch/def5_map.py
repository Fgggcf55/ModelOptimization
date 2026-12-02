"""Face 39: per-triangle, does the 3D area match its UV area times the surface?

A triangle whose 3D area is far above what its UV footprint can carry is either
indexed into the wrong vertices or mapped through the wrong parameters.
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    from forgebridge import cad_cells

    ident, target = int(sys.argv[1]), int(sys.argv[2])
    log = {"idx": 0, "uv": None, "surf": None}
    real_trim = cad_cells._trim_mesh
    real_pts = cad_cells._surface_points

    def pts(surf, us, vs, reverse):
        p, n = real_pts(surf, us, vs, reverse)
        if log["idx"] == target:
            log["uv"] = np.stack([us, vs], 1)
            log["surf"] = surf
            log["pos"] = np.array(p, copy=True)
        return p, n

    def trim(*a, **k):
        log["idx"] += 1
        out = real_trim(*a, **k)
        if log["idx"] - 1 == target:
            log["tri"] = np.array(out[1], copy=True)
            log["pos_out"] = np.array(out[0], copy=True)
        return out

    others = {}
    for name in ("_grid_mesh", "_plane_mesh"):
        real = getattr(cad_cells, name)

        def make(real):
            def wrap(*a, **k):
                log["idx"] += 1
                return real(*a, **k)
            return wrap

        others[name] = real
        setattr(cad_cells, name, make(real))

    cad_cells._surface_points = pts
    cad_cells._trim_mesh = trim
    cad_cells._connectivity_agrees = lambda *a, **k: (True, "")
    try:
        from forgebridge.cad_workspace import part_variant
        import shutil
        import tempfile
        work = Path(tempfile.mkdtemp(prefix=f"p{ident}-"))
        shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
        res = part_variant(work, dict(definition=ident, name="d", color=None,
                                      reference_span=1.0),
                           dict(ratio=1.0, mode="ngons"),
                           dict(reused=0, computed=0, cad_definitions_read=[]))
    finally:
        cad_cells._surface_points = real_pts
        cad_cells._trim_mesh = real_trim
        for name, real in others.items():
            setattr(cad_cells, name, real)

    uv, pos, tri, surf = log["uv"], log["pos"], log["tri"], log["surf"]
    print("uv %s  pos %s  tri %s" % (uv.shape, pos.shape, tri.shape))
    print("uv/pos rows agree: %s" % (len(uv) == len(pos)))
    c = pos[tri]
    a3 = 0.5 * np.linalg.norm(np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]), axis=1)
    cu = uv[tri]
    a2 = 0.5 * np.abs(
        (cu[:, 1, 0] - cu[:, 0, 0]) * (cu[:, 2, 1] - cu[:, 0, 1])
        - (cu[:, 2, 0] - cu[:, 0, 0]) * (cu[:, 1, 1] - cu[:, 0, 1]))
    mid = cu.mean(1)
    jac = np.empty(len(tri))
    for i, (u, v) in enumerate(mid):
        du = surf.DN(float(u), float(v), 1, 0)
        dv = surf.DN(float(u), float(v), 0, 1)
        jac[i] = np.linalg.norm(np.cross([du.X(), du.Y(), du.Z()],
                                         [dv.X(), dv.Y(), dv.Z()]))
    expect = a2 * jac
    ratio = a3 / np.maximum(expect, 1e-12)
    print("3D area %.2f   uv area %.4f   expected 3D %.2f" % (
        a3.sum(), a2.sum(), expect.sum()))
    print("ratio p50 %.3f p90 %.3f p99 %.3f max %.1f" % (
        *np.percentile(ratio, [50, 90, 99]), ratio.max()))
    bad = np.flatnonzero(ratio > 20)
    print("triangles with ratio > 20: %d" % len(bad))
    for j in bad[:8]:
        print("  tri %4d ratio %8.1f  a3 %9.2f  uv %s  pos %s" % (
            j, ratio[j], a3[j], np.round(cu[j], 4).tolist(),
            np.round(c[j], 2).tolist()))
    print("re-evaluating the biggest triangles from their uv corners:")
    for j in np.argsort(-a3)[:5]:
        q = np.asarray([surf.Value(float(u), float(v)).Coord() for u, v in cu[j]])
        a_re = 0.5 * np.linalg.norm(np.cross(q[1] - q[0], q[2] - q[0]))
        print("  tri %4d  uv %s" % (j, np.round(cu[j], 4).tolist()))
        print("     stored pos  %s  a %.2f" % (np.round(c[j], 2).tolist(), a3[j]))
        print("     re-evaluated %s  a %.2f" % (np.round(q, 2).tolist(), a_re))
    big = np.argsort(-a3)[:8]
    print("largest 3D triangles:")
    for j in big:
        print("  tri %4d a3 %9.2f ratio %6.2f uv %s" % (
            j, a3[j], ratio[j], np.round(cu[j], 4).tolist()))
    return 0


if __name__ == "__main__":
    sys.exit(main())

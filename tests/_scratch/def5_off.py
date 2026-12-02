"""Are def 5's six 10.9k faces actually on the source surface?

    python tests/_scratch/def5_off.py 5

For every trim call it takes the emitted triangle centroids, finds the distance
to the nearest source triangle (exact point-triangle distance over the source
triangles inside the face bbox) and reports the median.  On the surface -> the
source mesh is simply coarser there; off the surface -> the trim mapping folded.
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


def point_tri(points, tri):
    """Distance from each point to each triangle; returns (n, m) is too big, so
    reduce to nearest-point distance per point using the plane projection."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    ab, ac = b - a, c - a
    ap = points[:, None, :] - a[None, :, :]
    d1 = np.einsum("nmd,md->nm", ap, ab)
    d2 = np.einsum("nmd,md->nm", ap, ac)
    d00 = np.einsum("md,md->m", ab, ab)[None, :]
    d01 = np.einsum("md,md->m", ab, ac)[None, :]
    d11 = np.einsum("md,md->m", ac, ac)[None, :]
    den = d00 * d11 - d01 * d01
    den = np.where(np.abs(den) < 1e-18, 1e-18, den)
    v = (d11 * d1 - d01 * d2) / den
    w = (d00 * d2 - d01 * d1) / den
    v = np.clip(v, 0.0, 1.0)
    w = np.clip(w, 0.0, 1.0)
    v = np.where(v + w > 1.0, v / np.maximum(v + w, 1e-18), v)
    w = np.where(v + w > 1.0, w / np.maximum(v + w, 1e-18), w)
    closest = a[None, :, :] + v[:, :, None] * ab[None, :, :] + w[:, :, None] * ac[None, :, :]
    dist = np.linalg.norm(points[:, None, :] - closest, axis=2)
    return dist.min(axis=1), closest


def area(p, t):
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
        p = np.asarray(p, float)
        t = np.asarray(t)
        a1 = area(p, t)
        lo, hi = p.min(0), p.max(0)
        calls.append(dict(ntri=len(t), area=float(a1.sum()), lo=lo, hi=hi,
                          cent=((a1[:, None] * p[t].mean(1)).sum(0) / max(a1.sum(), 1e-30)),
                          cent_tri=p[t].mean(1)))
        return p, t, n

    def agree(source, triangles, p, t, angle=12.0):
        grab.setdefault("src", np.asarray(source, float))
        grab.setdefault("st", np.asarray(triangles))
        return True, ""

    cad_cells._trim_mesh = wrap
    cad_cells._connectivity_agrees = agree
    try:
        from forgebridge.cad_workspace import part_variant

        work = Path(tempfile.mkdtemp(prefix=f"O{ident}-"))
        shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
        part_variant(work, dict(definition=ident, name="d", color=None, reference_span=1.0),
                     dict(ratio=1.0, mode="ngons"),
                     dict(reused=0, computed=0, cad_definitions_read=[]))
    finally:
        cad_cells._trim_mesh = real
        cad_cells._connectivity_agrees = real_agree

    src = grab["src"]
    if float(src.max()) < 10.0:
        src = src * 1000.0
    st = grab["st"]
    print("source %d tri" % len(st))
    print("%-5s %6s %10s %10s %9s %9s  %s" %
          ("#", "tris", "area", "src area", "med dist", "p90 dist", "centre"))
    for i, c in enumerate(calls):
        if c["area"] < 5000.0:
            continue
        pad = 0.5
        lo, hi = c["lo"] - pad, c["hi"] + pad
        c0 = src[st].mean(1)
        sel = np.all((c0 >= lo) & (c0 <= hi), axis=1)
        tri = src[st[sel]]
        if not len(tri):
            print("%-5d %6d %10.1f  no source in box" % (i, c["ntri"], c["area"]))
            continue
        d, _ = point_tri(c["cent_tri"], tri)
        a1 = area(src, st[sel])
        print("%-5d %6d %10.1f %10.1f %9.4f %9.4f  %s" % (
            i, c["ntri"], c["area"], float(a1.sum()),
            float(np.median(d)), float(np.percentile(d, 90)),
            np.array2string(c["cent"], precision=1)))


if __name__ == "__main__":
    main()

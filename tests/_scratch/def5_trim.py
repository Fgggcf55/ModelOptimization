"""def 5: which face emits the extra area, and what does that face look like?

    python tests/_scratch/def5_trim.py [def] [x0 y0 z0 x1 y1 z1]

Wraps the three face meshers so each call reports its triangles, then prints a
table sorted by emitted area, flagging the calls whose triangles land in the
given box (default: the worst bin from ``def5_bins.py``).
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


def tri_area(p, t):
    c = np.asarray(p, dtype=float)[np.asarray(t)]
    n = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])
    return 0.5 * np.linalg.norm(n, axis=1), c.mean(axis=1)


def main():
    from forgebridge import cad_cells

    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    zone = [float(x) for x in sys.argv[2:8]] if len(sys.argv) >= 8 and sys.argv[2] != "ratio" else None
    calls = []
    grab = {}

    def fake(source, triangles, p, t, angle=12.0):
        grab.update(src=np.asarray(source, float), st=np.asarray(triangles),
                    p=np.asarray(p, float).copy(), t=np.asarray(t).copy())
        return True, ""

    real_agree = cad_cells._connectivity_agrees
    real_tess = cad_cells.tessellate
    originals = {}
    for name, kind in (("_trim_mesh", "trim"), ("_grid_mesh", "grid"),
                       ("_plane_mesh", "plane")):
        originals[name] = getattr(cad_cells, name)

        def make(real, kind):
            def wrap(*a, **k):
                out = real(*a, **k)
                p, t = out[0], out[1]
                a1, c1 = tri_area(p, t)
                surf = a[0]
                rec = dict(kind=kind, ntri=len(t), area=float(a1.sum()),
                           lo=np.min(np.asarray(p, float), axis=0),
                           hi=np.max(np.asarray(p, float), axis=0),
                           centre=float((a1[:, None] * c1).sum(0)[2]) if len(t) else 0.0,
                           type=type(surf).__name__,
                           bounds=[float(x) for x in np.ravel(a[1])],
                           p=np.asarray(p, float), t=np.asarray(t))
                rec["cent"] = ((a1[:, None] * c1).sum(0) / max(a1.sum(), 1e-30)
                               if len(t) else np.zeros(3))
                calls.append(rec)
                return out
            return wrap

        setattr(cad_cells, name, make(originals[name], kind))

    def tess(*a, **k):
        out = real_tess(*a, **k)
        grab["runs"] = out[3]["cad_runs"]
        return out

    cad_cells._connectivity_agrees = fake
    cad_cells.tessellate = tess
    try:
        from forgebridge.cad_workspace import part_variant

        work = Path(tempfile.mkdtemp(prefix=f"t{ident}-"))
        shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
        part_variant(work, dict(definition=ident, name="d", color=None,
                                reference_span=1.0),
                     dict(ratio=1.0, mode="ngons"),
                     dict(reused=0, computed=0, cad_definitions_read=[]))
    finally:
        cad_cells._connectivity_agrees = real_agree
        cad_cells.tessellate = real_tess
        for name, real in originals.items():
            setattr(cad_cells, name, real)

    s1, s2 = sum(c["area"] for c in calls), 0.0
    print("calls %d, emitted %.4f m2" % (len(calls), s1))
    by_ratio = "ratio" in sys.argv
    def diag2(c):
        d = float(np.linalg.norm(c["hi"] - c["lo"]))
        return max(d * d, 1e-12)
    order = sorted(range(len(calls)),
                   key=lambda i: -(calls[i]["area"] / diag2(calls[i]) if by_ratio
                                   else calls[i]["area"]))
    print("%-5s %-14s %7s %8s %9s %8s  %-24s %s" %
          ("#", "kind", "tris", "area", "area/diag2", "loops", "centre", "type"))
    kinds = {}
    for c in calls:
        e = kinds.setdefault(c["kind"], [0, 0.0])
        e[0] += 1
        e[1] += c["area"]
    print("by kind: %s" % {k: (v[0], round(v[1] / 1e6, 4)) for k, v in kinds.items()})
    bad = [c for c in calls if c["area"] / diag2(c) > 1.0]
    print("ratio>1: %d calls, %.4f m2" % (len(bad), sum(c["area"] for c in bad) / 1e6))
    for i in order[:20]:
        c = calls[i]
        diag = float(np.linalg.norm(c["hi"] - c["lo"]))
        print("%-5d %-14s %7d %8.4f %9.3f %8s  %-24s %s" % (
            i, c["kind"], c["ntri"], c["area"],
            c["area"] / max(diag * diag, 1e-12), c.get("loops", "-"),
            np.array2string(c["cent"], precision=3), c["type"]))
    if zone:
        lo, hi = np.array(zone[:3]) * 1000.0, np.array(zone[3:]) * 1000.0
        print("\nzone %s .. %s (mm)" % (np.round(lo, 1), np.round(hi, 1)))
        for i, c in enumerate(calls):
            c2 = np.asarray(c["p"], float)[c["t"]].mean(1)
            sel = np.all((c2 >= lo) & (c2 <= hi), axis=1)
            if not sel.any():
                continue
            a1, _ = tri_area(c["p"], c["t"])
            print("  call %3d %-6s %5d/%5d tri in zone, area %10.3f  face bbox %s .. %s  %s"
                  % (i, c["kind"], int(sel.sum()), c["ntri"], float(a1[sel].sum()),
                     np.array2string(c["lo"], precision=1),
                     np.array2string(c["hi"], precision=1), c["type"]))
            q = np.flatnonzero(sel)
            q = q[np.argsort(-a1[q])][:6]
            for j in q:
                tri = c["t"][j]
                print("      a %10.3f  v %s" % (a1[j], np.array2string(
                    np.asarray(c["p"], float)[tri], precision=2)))
    # the paved mesh in the same zone, for orientation
    if zone and "p" in grab:
        c2 = grab["p"][grab["t"]].mean(1) * 1000.0
        sel = np.all((c2 >= lo) & (c2 <= hi), axis=1)
        a1, _ = tri_area(grab["p"], grab["t"])
        print("\n  paved: %d tri in zone, area %.5f" % (int(sel.sum()), float(a1[sel].sum())))
        runs = grab.get("runs") or []
        owner, start = [], 0
        for k, run in enumerate(runs):
            owner.append(np.full(int(run[1]), k))
        owner = np.concatenate(owner) if owner else np.zeros(len(sel), dtype=int)
        hit = {}
        for k, a in zip(owner[sel], a1[sel]):
            e = hit.setdefault(int(k), [0, 0.0])
            e[0] += 1
            e[1] += float(a)
        for k, (n, a) in sorted(hit.items(), key=lambda kv: -kv[1][1])[:6]:
            c3 = calls[k] if k < len(calls) else None
            print("    face %-4d %-6s %6d tri %8.5f  bbox %s .. %s" % (
                k, c3["kind"] if c3 else "?", n, a,
                np.array2string(c3["lo"], precision=1) if c3 else "-",
                np.array2string(c3["hi"], precision=1) if c3 else "-"))
        cs = grab["src"][grab["st"]].mean(1) * 1000.0
        sel2 = np.all((cs >= lo) & (cs <= hi), axis=1)
        a2, _ = tri_area(grab["src"], grab["st"])
        print("  source: %d tri in zone, area %.5f" % (int(sel2.sum()), float(a2[sel2].sum())))
        # spread of our vertices vs the source's in the zone: is ours a shell?
        pv = grab["p"][np.unique(grab["t"][sel])] * 1000.0
        sv = grab["src"][np.unique(grab["st"][sel2])] * 1000.0
        print("  our verts  %d  lo %s hi %s" % (len(pv), np.array2string(pv.min(0), precision=2),
                                               np.array2string(pv.max(0), precision=2)))
        print("  src verts  %d  lo %s hi %s" % (len(sv), np.array2string(sv.min(0), precision=2),
                                               np.array2string(sv.max(0), precision=2)))
    # dump the meshes of the faces that touch the zone, for offline analysis
    if zone:
        out = HERE / "_out" / f"def{ident}_zone.npz"
        out.parent.mkdir(exist_ok=True)
        keep = {}
        for i, c in enumerate(calls):
            c2 = np.asarray(c["p"], float)[c["t"]].mean(1)
            if np.all((c2 >= lo) & (c2 <= hi), axis=1).any():
                keep["p%d" % i] = np.asarray(c["p"], float)
                keep["t%d" % i] = np.asarray(c["t"], int)
        keep["paved_p"] = grab["p"]
        keep["paved_t"] = grab["t"]
        keep["src_p"] = grab["src"]
        keep["src_t"] = grab["st"]
        keep["zone"] = np.array([lo, hi])
        np.savez_compressed(out, **keep)
        print("\n  dumped %s (%d face meshes)" % (out.name, (len(keep) - 5) // 2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

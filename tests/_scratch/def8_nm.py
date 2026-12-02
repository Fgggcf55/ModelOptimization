"""Diagnose def 8 / def 5: pave anyway, then look at the bad edges.

    FB_WIRE_DEBUG=1 python tests/_scratch/def8_nm.py 8 12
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


def main():
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    from forgebridge import cad_cells
    from forgebridge.cad_workspace import part_variant

    grab = {}

    def fake(source, triangles, p, t, angle=12.0):
        p = np.asarray(p, dtype=float)
        t = np.asarray(t, dtype=np.int64)
        grab["p"], grab["t"], grab["src"], grab["srctri"] = p, t, source, triangles
        grab["angle"] = angle
        grab["mine"] = cad_cells._mesh_stats(p, t)
        grab["theirs"] = cad_cells._mesh_stats(source, triangles)
        return True, ""

    cad_cells._connectivity_agrees = fake

    work = Path(tempfile.mkdtemp(prefix=f"d{ident}-"))
    shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
    row = dict(definition=ident, name=f"def{ident}", color=None, reference_span=1.0)
    scope = dict(reused=0, computed=0, cad_definitions_read=[])
    result = part_variant(work, row, dict(ratio=1.0, mode="ngons"), scope)
    print("triangles", result.get("triangles"), "src", result.get("source_triangles"),
          "angle", grab.get("angle"), "params", bool(result.get("surface_parameters")))
    if not grab:
        print("no pawed mesh (fell back before the check)")
        return 0
    mine, theirs = grab["mine"], grab["theirs"]
    sl = cad_cells._sliver_mask(grab["p"], grab["t"])
    lim = np.finfo(np.float32).eps * float(np.max(np.abs(grab["p"])))
    print("sliver now: %d of %d, limit %.3g, max|p| %.1f" % (int((~sl).sum()), len(sl), lim, float(np.max(np.abs(grab["p"])))))
    _c = np.asarray(grab["p"], dtype=float)[np.asarray(grab["t"])]
    _s0 = _c[:,1]-_c[:,0]; _s2 = _c[:,2]-_c[:,1]; _s1 = _c[:,0]-_c[:,2]
    _long = np.max(np.linalg.norm(np.stack((_s0,_s2,_s1)), axis=2), axis=0)
    _area = 0.5*np.linalg.norm(np.cross(_s0, -_s1), axis=1)
    _r = 2*_area/(lim*_long)
    print("sliver ratio (2A/(lim*L)) q: %s" % np.array2string(np.sort(_r)[[0,len(_r)//2,-1]], precision=3))
    _h = 2*_area/np.maximum(_long,1e-30)
    print("height (m) q: %s  limit %.3g" % (np.array2string(np.sort(_h)[[0,len(_h)//2,-1]], precision=3), lim))
    print("mine", {k: mine[k] for k in ("v", "e", "f", "open", "manifold", "nonmanifold", "euler")})
    print("theirs", {k: theirs[k] for k in ("v", "e", "f", "open", "manifold", "nonmanifold", "euler")})
    p, t = grab["p"], grab["t"]
    from forgebridge.simplification import _components
    _, ids = np.unique(np.round(p * 1e7).astype(np.int64), axis=0, return_inverse=True)
    faces = ids[t]
    edges = np.vstack((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
    keys, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    # Per-edge largest incident triangle area: a contact line whose faces are all
    # smaller than the float32 export grid cannot survive the export at all.
    tri = np.asarray(t)
    corner = p[tri]
    nrm = np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0])
    area = 0.5 * np.linalg.norm(nrm, axis=1)
    longest = np.max(np.stack((np.linalg.norm(corner[:, 1] - corner[:, 0], axis=1),
                               np.linalg.norm(corner[:, 2] - corner[:, 1], axis=1),
                               np.linalg.norm(corner[:, 0] - corner[:, 2], axis=1))), axis=0)
    height = 2.0 * area / np.maximum(longest, 1e-30)
    edge_id = np.unique(np.sort(edges, axis=1), axis=0, return_inverse=True)[1]
    edge_id = np.asarray(edge_id).reshape(3, -1).ravel()
    tri_id = np.tile(np.arange(len(tri)), 3)
    big = np.zeros(len(keys))
    np.maximum.at(big, edge_id, height[tri_id])
    limit = np.finfo(np.float32).eps * float(np.max(np.abs(p)))
    tiny = limit * limit
    for name, sel in (("all", counts >= 1), ("nm", counts > 2)):
        if not sel.any():
            continue
        vals = np.sort(big[sel])
        q = [float(vals[int(k * (len(vals) - 1))]) for k in (0, .25, .5, .75, .9, 1)]
        print("%s edges %d  worst blade height q %s  over limit(%.3g): %d"
              % (name, len(vals), ["%.3g" % v for v in q], limit, int((vals > limit).sum())))
    for label, sel in (("three-times", counts > 2), ("open", counts == 1)):
        bad = keys[sel]
        if not len(bad):
            continue
        print("\n%s edges: %d" % (label, len(bad)))
        # cluster by midpoint, rounded to 1e-3 mm
        mid = (p[bad[:, 0]] + p[bad[:, 1]]) * 0.5
        length = np.linalg.norm(p[bad[:, 0]] - p[bad[:, 1]], axis=1)
        order = np.lexsort((mid[:, 2], mid[:, 1], mid[:, 0]))
        for i in order[:40]:
            print("  mid %s len %.4f  n=%d" % (np.array2string(mid[i], precision=2), length[i], counts[sel][i]))
    # per-face ownership of the three-times edges
    if (counts > 2).any():
        bad = set(map(tuple, keys[counts > 2].tolist()))
        bad_t = keys[counts > 2]
        hits = []
        for fi, f in enumerate(faces):
            for a, b in ((0, 1), (1, 2), (2, 0)):
                if tuple(sorted((f[a], f[b]))) in bad:
                    hits.append(fi)
                    break
        hits = np.asarray(hits)
        owners = {}
        for fi in hits:
            owners.setdefault(int(fi), 0)
            owners[int(fi)] += 1
        # Do two sheets meet here, facing each other, or is one sheet cracked?
        tri = np.asarray(t)
        nrm = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])
        area = 0.5 * np.linalg.norm(nrm, axis=1)
        unit = nrm / np.maximum(np.linalg.norm(nrm, axis=1)[:, None], 1e-30)
        print("\nfour faces per bad edge (normal dot of each pair, areas):")
        for e in bad_t[:8]:
            a, b = int(e[0]), int(e[1])
            touch = []
            for fi, f in enumerate(faces):
                for x, y in ((0, 1), (1, 2), (2, 0)):
                    if {int(f[x]), int(f[y])} == {a, b}:
                        touch.append(fi)
                        break
            if len(touch) < 2:
                continue
            dots = [(round(float(np.dot(unit[i], unit[j])), 3), round(float(area[i]), 6),
                     round(float(area[j]), 6)) for k, i in enumerate(touch) for j in touch[k + 1:]]
            print("  edge %s..%s  n=%d  %s" % (
                np.array2string(p[a], precision=3), np.array2string(p[b], precision=3),
                len(touch), dots))

        # How does the source mesh look at those endpoints?  A 3-sheet line that
        # the source does not have means our samples welded what it left apart.
        src = np.asarray(grab["src"], dtype=float)
        ends = np.unique(bad_t.ravel())
        print("\nendpoint check (our xyz, source vertices within 0.02 mm):")
        for v in ends[:12]:
            d = np.linalg.norm(src - p[v], axis=1)
            near = np.sort(d)[:4]
            n = int((d < 0.02).sum())
            print("  %s  src within .02: %d  nearest %s" % (
                np.array2string(p[v], precision=4), n, np.array2string(near, precision=5)))
            if n:
                pts = np.unique(np.round(src[d < 0.02], 4), axis=0)
                for q in pts[:6]:
                    print("     src %s" % np.array2string(q, precision=4))
        print("\nfaces touching three-times edges: %d (of %d)" % (len(hits), len(faces)))
        comps = _components(faces[hits], len(ids)) if len(hits) else []
        print("their components:", len(comps))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())

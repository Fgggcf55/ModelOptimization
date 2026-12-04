"""Connectivity parity (V3): after matching vertices by position, do the two
sides build the same polygons?

    python tests/_scratch/v3_index.py [def] [angle] [face,face,...]

V2 says where the vertices are. V3 asks who is joined to whom -- the charter's
"index equivalence, allowing a global renumbering". The renumbering has to come
from somewhere, and the only honest source is position: V2 already established
that our vertices sit within 0.05 mm of MoI's, so nearest neighbour gives the
bijection, and V3 is then a set comparison on that bijection.

Comparing triangles directly is wrong and this probe's first version proved it:
on face 12 we report 33 edges and MoI 25, and the difference is exactly the 8
diagonals of 8 quads. MoI exports cells, we export their two halves, so the
comparison has to be on cells. ``_grid_mesh`` emits each cell as a consecutive
triangle pair ("the pair is still emitted as (first, second) so the layout can
read the cell back as a quad"), so a pair whose triangles share an edge is
rejoined into its ring; a trim-meshed face has no such pairing and its triangles
are compared as triangles, which is what it actually builds.

A ring is compared in canonical form -- rotated to start at its smallest vertex,
direction chosen to make the sequence lexicographically smaller -- so a
different starting corner or a flipped winding is not a difference. Two numbers
are printed per face: cells matched, and cells that only one side has.

MoI does not weld its export (charter 121.5), so both sides are welded first:
ours at 1 nm (the exporter's own duplicate removal), MoI's at 0.05 mm (the same
corner is emitted twice, 0.051 mm apart, on face 18).
"""
import json
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
WANT = ([int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3
        else [12, 13, 15, 17, 31])
TOL = float(sys.argv[4]) if len(sys.argv) > 4 else 0.05

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k))
           for k, n in counts.items()}


def weld(P, tol):
    """Union-find weld; returns condensed points and the old->new map."""
    n = len(P)
    par = list(range(n))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    for i in range(n):
        for j in np.where(np.linalg.norm(P - P[i], axis=1) <= tol)[0]:
            a, b = find(i), find(int(j))
            if a != b:
                par[a] = b
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    keys = sorted(groups)
    remap = np.zeros(n, int)
    pts = np.zeros((len(keys), 3))
    for new, k in enumerate(keys):
        for i in groups[k]:
            remap[i] = new
        pts[new] = P[groups[k]].mean(0)
    return pts, remap


def rings_of(t, pole):
    """Rebuild cells: a consecutive triangle pair sharing an edge is one quad.

    A pole face emits one triangle per cell, not two: the closed half has two
    equal indices and is dropped, so the indices are no longer pairs and rejoining
    them would fuse two neighbouring fan cells into a quad (this probe's first
    version did exactly that on face 13 and reported 3 cells against MoI's 6).
    """
    if pole:
        return [[int(x) for x in row] for row in t]
    out = []
    i = 0
    while i < len(t):
        if i + 1 < len(t):
            a, b = t[i], t[i + 1]
            shared = set(int(x) for x in a) & set(int(x) for x in b)
            if len(shared) == 2 and len(set(int(x) for x in a) | set(int(x) for x in b)) == 4:
                p, q = sorted(shared)
                third = [int(x) for x in a if int(x) not in shared][0]
                other = [int(x) for x in b if int(x) not in shared][0]
                out.append([p, third, q, other])
                i += 2
                continue
        out.append([int(x) for x in t[i]])
        i += 1
    return out


def canon(ring, relabel):
    # MoI does not weld its export: the apex of a fan cell is listed twice
    # (poly 138 has 0.5079 twice at v=1), so a collapsed corner arrives as a
    # duplicate slot.  Drop repeats of the previous vertex before canonicalising;
    # otherwise the same triangle reads as a 4-gon on one side and a 3-gon on
    # the other.
    r = []
    for x in ring:
        if not r or r[-1] != x:
            r.append(x)
    if len(r) > 1 and r[0] == r[-1]:
        r.pop()
    if len(r) < 3:
        return ()
    r = [relabel[x] for x in ring] if False else [relabel[x] for x in r]
    k = r.index(min(r))
    r = r[k:] + r[:k]
    rev = r[:1] + r[1:][::-1]
    k = rev.index(min(rev))
    rev = rev[k:] + rev[:k]
    return tuple(min(r, rev))


# --- our mesh ----------------------------------------------------------------
ours = {}
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
    p = np.asarray(p, float)
    t = np.asarray(t, int)
    # Round-trip through the exporter's own 1 nm duplicate removal.
    key = np.round(p, 9)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    pole = False
    if sides:
        try:
            pole = any(sides[k]["pole"] for k in (0, 1, 2, 3))
        except (KeyError, TypeError):
            pole = False
    ours[i + 1] = (p[first], inv[t].reshape(t.shape),
                   rings_of(inv[t].reshape(t.shape), pole))

# --- MoI mesh ----------------------------------------------------------------
V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
owner = np.array(json.loads(
    Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

moi = {}
for k in range(len(faces)):
    idx = np.where(owner == k)[0]
    if not len(idx):
        continue
    used = sorted({j for i in idx for j in F[i]})
    pos = {j: n for n, j in enumerate(used)}
    P, remap = weld(V[used], TOL)
    moi[k + 1] = (P, [[int(remap[pos[j]]) for j in F[i]] for i in idx])


print("V3: cells after a position-matched renumbering (tol %.2f mm)" % TOL)
print("%4s %6s %6s %7s %6s %5s %6s %6s %6s %7s %6s"
      % ("face", "oursV", "moiV", "miss", "oursC", "moiC", "both", "ours", "moi",
         "maxdist", "V3"))
rows = []
for k in WANT:
    if k not in ours or k not in moi:
        print("%4d  not bound" % k)
        continue
    (A, t, ro), (B, rm) = ours[k], moi[k]
    d = np.linalg.norm(A[:, None, :] - B[None, :, :], axis=2)
    ia = d.argmin(1)                       # our vertex -> MoI vertex
    dist = d[np.arange(len(A)), ia]
    miss = int((dist > TOL).sum())
    # MoI vertex -> our vertex, only where mutual, so a ring maps or drops
    ib = d.argmin(0)
    relabel = {}
    for v in range(len(B)):
        if dist[ib[v]] <= TOL and ia[ib[v]] == v:
            relabel[v] = int(ib[v])
    so = {canon(r, {j: j for j in range(len(A))}) for r in ro}
    sm = {canon(r, relabel) for r in rm if all(j in relabel for j in r)}
    both, only_o, only_m = len(so & sm), len(so - sm), len(sm - so)
    hist_o = {}
    for r in ro:
        hist_o[len(r)] = hist_o.get(len(r), 0) + 1
    hist_m = {}
    for r in rm:
        r2 = [x for i, x in enumerate(r) if i == 0 or x != r[i - 1]]
        if len(r2) > 1 and r2[0] == r2[-1]:
            r2.pop()
        hist_m[len(r2)] = hist_m.get(len(r2), 0) + 1
    ok = "PASS" if both == len(so) == len(sm) else "FAIL"
    print("%4d %6d %6d %7d %6d %5d %6d %6d %6d %7.4f %6s"
          % (k, len(A), len(B), miss, len(so), len(sm), both, only_o, only_m,
             float(dist.max()), ok))
    print("     ring sizes  ours %s  moi %s"
          % (dict(sorted(hist_o.items())), dict(sorted(hist_m.items()))))
    rows.append((k, len(A), len(B), miss, len(so), len(sm), both, only_o, only_m,
                 float(dist.max())))

if rows:
    print("\ncells matched %d of ours %d / moi %d over %d faces  (%s)"
          % (sum(r[6] for r in rows), sum(r[4] for r in rows),
             sum(r[5] for r in rows), len(rows),
             "PASS" if all(r[6] == r[4] == r[5] for r in rows) else "FAIL"))

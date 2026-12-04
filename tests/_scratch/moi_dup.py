"""How far apart MoI's own duplicate vertices are, per face.

    python tests/_scratch/moi_dup.py [def] [face,face,...]

MoI does not weld its export (charter §121.5): the same corner is emitted once per
polygon that touches it, each evaluated from its own surface, so the copies
disagree by a few hundredths of a millimetre.  That number is the floor under the
V2 bar -- if a face's copies scatter by 0.051 mm, no mesh with one vertex per
location can be within 0.05 mm of all of them.

The OBJ carries 8 decimals (1e-5 mm), so this is not print precision.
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
WANT = ([int(x) for x in sys.argv[2].split(",")] if len(sys.argv) > 2
        else [12, 13, 17, 18])

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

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


def clusters(P, tol):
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
    return list(groups.values())


for face in WANT:
    idx = np.where(owner == face - 1)[0]
    if not len(idx):
        print("face %2d  not bound" % face)
        continue
    P = np.unique(np.round(np.concatenate([V[f] for f in (F[i] for i in idx)]), 6), axis=0)
    line = "face %2d  unique %3d" % (face, len(P))
    for tol in (0.01, 0.05, 0.1):
        g = clusters(P, tol)
        spread = max((np.linalg.norm(P[c][:, None] - P[c][None], axis=2).max()
                      for c in g if len(c) > 1), default=0.0)
        line += "  |weld %.2f: %2d cl (max pair %.4f)" % (tol, len(g), spread)
    print(line)

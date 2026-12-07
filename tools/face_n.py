"""Measure MoI's base column count n per face, offline, from arc length.

    ./runtime/python.exe tools/face_n.py [def] [--samples 4000]

Round 5 established the model: the base columns are an equal-arc-length division of
the trimmed parameter range, which is why face 15/31 reads as exact k/7 in the OBJ
(a ruled strip, where arc length and parameter coincide) while face 23 reads as
scattered values (uneven curvature).  So n can be measured rather than waited for:
take the UV boundaries MoI's own OBJ uses, convert them to arc length along the
face's iso-curve, and fit k/n.

That produces one n per CAD face -- dozens of samples instead of the four
(6/7/8/11) the earlier rounds had -- which is what a rule for n would have to be
fitted against.

The OBJ also carries T-vertices (neighbour-union points written into a polygon's
boundary), so the fit scores how many of the values land on k/n rather than
demanding all of them.
"""
import argparse
import collections
import json
import math
import pathlib
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests")

from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

STORE = "tests/runs/hull4/out/USSnathonjames01assem.glb.cad"


def obj_uv(path, owner_path):
    owner = json.loads(open(owner_path, encoding="utf-8").read())["owner"]
    uvs, faces = [], []
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("vt "):
            parts = line.split()
            uvs.append((float(parts[1]), float(parts[2])))
        elif line.startswith("f "):
            faces.append(line.split()[1:])
    buckets = collections.defaultdict(set)
    for i, face in enumerate(faces):
        if i >= len(owner) or int(owner[i]) < 0:
            continue
        for token in face:
            parts = token.split("/")
            if len(parts) > 1 and parts[1]:
                buckets[int(owner[i])].add(int(parts[1]) - 1)
    out = {}
    for face, index in buckets.items():
        out[face] = (sorted({round(uvs[i][0], 8) for i in index}),
                     sorted({round(uvs[i][1], 8) for i in index}))
    return out


def arc_table(surf, bounds, axis, fraction, samples):
    """Cumulative chord length along an iso-curve, and the mapping param -> s."""
    try:
        curve, a, b = C._iso(surf, bounds, axis, fraction)
    except Exception:  # noqa: BLE001 - a face without a usable iso line
        return None
    if b <= a:
        return None
    ts = [a + (b - a) * i / samples for i in range(samples + 1)]
    pts = []
    for t in ts:
        point = curve.Value(float(t))
        pts.append((point.X(), point.Y(), point.Z()))
    cum = [0.0]
    for i in range(1, len(pts)):
        dx = pts[i][0] - pts[i - 1][0]
        dy = pts[i][1] - pts[i - 1][1]
        dz = pts[i][2] - pts[i - 1][2]
        cum.append(cum[-1] + math.sqrt(dx * dx + dy * dy + dz * dz))
    total = cum[-1]
    if total <= 0:
        return None
    return ts, cum, total, a, b


def arc_at(table, value):
    """Arc length fraction at parameter `value`, by linear interpolation."""
    ts, cum, total, a, b = table
    if not (a <= value <= b):
        return None
    # binary search on the monotone ts
    lo, hi = 0, len(ts) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if ts[mid] <= value:
            lo = mid
        else:
            hi = mid
    span = ts[hi] - ts[lo]
    frac = 0.0 if span <= 0 else (value - ts[lo]) / span
    return (cum[lo] + (cum[hi] - cum[lo]) * frac) / total


def fit_n(values, tol=2e-3, n_max=64):
    """Best n such that most of `values` land on k/n (values are already 0..1)."""
    if len(values) < 3:
        return (None, 0.0)
    best = (None, 0.0)
    for n in range(2, n_max + 1):
        hits = sum(1 for v in values if abs(v * n - round(v * n)) <= tol)
        score = hits / len(values)
        if score > best[1] + 1e-9:
            best = (n, score)
        elif abs(score - best[1]) <= 1e-9 and best[0] and n < best[0]:
            best = (n, score)
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("definition", nargs="?", type=int, default=9)
    ap.add_argument("--obj", default="tests/_scratch/_out/hull4_uc.obj")
    ap.add_argument("--owner", default="tests/_scratch/_out/moi_owner.json")
    ap.add_argument("--samples", type=int, default=4000)
    ap.add_argument("--tol", type=float, default=2e-3)
    ns = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    _doc, label = cad_source.read_definition(pathlib.Path(STORE) / ("%d.xbf" % ns.definition))
    faces, _edges = C._faces(XCAFDoc_ShapeTool.GetShape_s(label), tolerant=True)
    uvs = obj_uv(ns.obj, ns.owner)

    print("%-5s %-6s %-5s  %-14s %-14s" % ("face", "polys", "type", "n_u (arc)", "n_v (arc)"))
    measured = {}
    for index, (surf, bounds, _rev, _loops, _sides) in enumerate(faces):
        if index not in uvs:
            continue
        us, vs = uvs[index]
        kind = int(surf.GetType()) if hasattr(surf, "GetType") else -1
        polys = None
        row = {"type": kind}
        for axis, values in ((0, us), (1, vs)):
            if len(values) < 3:
                row["n_%s" % ("u" if axis == 0 else "v")] = (None, 0.0)
                continue
            table = arc_table(surf, bounds, axis, 0.5, ns.samples)
            if table is None:
                row["n_%s" % ("u" if axis == 0 else "v")] = (None, 0.0)
                continue
            fractions = [arc_at(table, v) for v in values]
            fractions = [f for f in fractions if f is not None]
            row["n_%s" % ("u" if axis == 0 else "v")] = fit_n(fractions, ns.tol)
        measured[index] = row
        print("%-5d %-6s %-5d  %-14s %-14s"
              % (index + 1, "",
                 kind,
                 "%s (%.0f%%)" % (row["n_u"][0], 100 * row["n_u"][1]),
                 "%s (%.0f%%)" % (row["n_v"][0], 100 * row["n_v"][1])))

    good = [(i + 1, r["n_u"][0]) for i, r in measured.items() if r["n_u"][1] > 0.9]
    print("\nfaces whose u fits one n at >90%%: %s" % good)
    ns_seen = sorted({n for _f, n in good if n})
    print("distinct n measured: %s" % ns_seen)
    return 0


if __name__ == "__main__":
    sys.exit(main())


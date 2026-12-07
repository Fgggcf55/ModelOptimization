"""Are MoI's cell boundaries dyadic (k/2^m) or an n-equal division (k/n)?

    ./runtime/python.exe tools/uv_check.py <obj> [--group N]

The OBJ MoI writes carries texture coordinates, and for this exporter those are
the surface parameters, so the question that took sixty rounds of mesh fitting can
be answered from the file alone.

For every group in the OBJ this collects the `vt` values its faces use, normalises
them by the group's own range, and then asks which model explains the set better:

    dyadic   every value is k / 2^m          (a midpoint k-d tree: the only thing
                                              SubdivideNode can produce)
    equal    every value is k / n, one n     (an n-equal base grid, which is what
                                              sections 134 and 153 measured)

The two are mutually exclusive for a group with more than a few boundaries: 1/11 is
not a dyadic fraction, and 1/8 is not k/n for n = 11.
"""
import argparse
import collections
import sys


def read_obj(path):
    verts = []
    uvs = []
    groups = collections.OrderedDict()
    name = "(default)"
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("vt "):
            parts = line.split()
            uvs.append((float(parts[1]), float(parts[2])))
        elif line.startswith("v "):
            verts.append(line)
        elif line.startswith("o ") or line.startswith("g "):
            name = line.strip()
            groups.setdefault(name, [])
        elif line.startswith("f "):
            groups.setdefault(name, []).append(line)
    return verts, uvs, groups


def dyadic_error(value, max_m=14):
    best = (None, 1.0)
    for m in range(0, max_m + 1):
        scaled = value * (1 << m)
        err = abs(scaled - round(scaled))
        if err < best[1]:
            best = (m, err)
    return best


def equal_error(values, low, high):
    """Fit one n to every value; returns (n, worst residual in units of 1/n)."""
    span = high - low
    if span <= 0:
        return (None, 1.0)
    best = (None, 1.0)
    for n in range(2, 81):
        worst = 0.0
        for value in values:
            t = (value - low) / span * n
            worst = max(worst, abs(t - round(t)))
        if worst < best[1]:
            best = (n, worst)
    return best


def fit_base(values, tol=1e-5, n_max=80):
    """Which n explains most of these values as k/n?

    A mixed set is a base grid plus per-cell bisection, so the base points are a
    *subset* of the values.  Scoring n by how many values land on k/n finds the
    base even when the set also contains 1/(2n) midpoints.
    """
    if len(values) < 3 or values[-1] <= values[0]:
        return (None, 0.0)
    span = values[-1] - values[0]
    best = (None, 0.0)
    for n in range(2, n_max + 1):
        hits = 0
        for value in values:
            t = (value - values[0]) / span * n
            if abs(t - round(t)) <= tol:
                hits += 1
        score = hits / len(values)
        # Prefer the *smallest* n on a tie: every multiple of the base also
        # explains the base points (77 explains k/7 exactly), and the base is the
        # coarsest grid that does.
        if score > best[1] + 1e-9 or (abs(score - best[1]) <= 1e-9 and n < (best[0] or 10 ** 9)):
            best = (n, score)
    return best


def per_face(path, owner_path):
    """Group the OBJ's polygons by CAD face through the owner table, then fit n."""
    import json
    owner = json.loads(open(owner_path, encoding="utf-8").read())["owner"]
    uvs = []
    faces = []
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("vt "):
            parts = line.split()
            uvs.append((float(parts[1]), float(parts[2])))
        elif line.startswith("f "):
            faces.append(line.split()[1:])
    print("%d vt, %d faces, %d owner entries" % (len(uvs), len(faces), len(owner)))
    buckets = collections.OrderedDict()
    for i, face in enumerate(faces):
        if i >= len(owner):
            break
        who = int(owner[i])
        if who < 0:
            continue
        bucket = buckets.setdefault(who, set())
        for token in face:
            parts = token.split("/")
            if len(parts) > 1 and parts[1]:
                bucket.add(int(parts[1]) - 1)
    print("\n%5s %5s %5s %5s   %s" % ("face", "polys", "n_u", "n_v", "note"))
    for who in sorted(buckets):
        index = buckets[who]
        us = sorted({round(uvs[i][0], 9) for i in index})
        vs = sorted({round(uvs[i][1], 9) for i in index})
        polys = sum(1 for i in range(min(len(faces), len(owner))) if int(owner[i]) == who)
        nu, su = fit_base(us) if len(us) > 2 else (None, 0.0)
        nv, sv = fit_base(vs) if len(vs) > 2 else (None, 0.0)
        note = ""
        if nu and su > 0.999:
            note += "u exact n=%d " % nu
        if nv and sv > 0.999:
            note += "v exact n=%d " % nv
        print("%5d %5d %5s %5s   %s" % (who + 1, polys,
                                        "%s(%.0f%%)" % (nu, 100 * su), "%s(%.0f%%)" % (nv, 100 * sv), note))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("obj")
    ap.add_argument("--owner", help="the moi_owner json binding polygons to CAD faces")
    ns = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if ns.owner:
        return per_face(ns.obj, ns.owner)

    _verts, uvs, groups = read_obj(ns.obj)
    print("%s: %d vt, %d groups" % (ns.obj, len(uvs), len(groups)))

    total_dyadic = total_equal = 0
    for name, faces in groups.items():
        index = set()
        for face in faces:
            for token in face.split()[1:]:
                parts = token.split("/")
                if len(parts) > 1 and parts[1]:
                    index.add(int(parts[1]) - 1)
        if not index:
            continue
        us = sorted({round(uvs[i][0], 9) for i in index})
        vs = sorted({round(uvs[i][1], 9) for i in index})
        print("\n%-46s %3d polys, %3d u, %3d v" % (name[:46], len(faces), len(us), len(vs)))
        for label, values in (("u", us), ("v", vs)):
            if len(values) < 2:
                continue
            low, high = values[0], values[-1]
            n, equal_res = equal_error(values, low, high)
            worst_m, worst_dy = 0, 0.0
            for value in values:
                m, err = dyadic_error((value - low) / (high - low) if high > low else 0.0)
                if err > worst_dy:
                    worst_m, worst_dy = m, err
            verdict = "DYADIC" if worst_dy < 1e-6 else ("EQUAAL n=%d" % n if equal_res < 1e-6 else "neither")
            print("   %s: n=%s res=%.2e | dyadic<=2^-%d res=%.2e | %s"
                  % (label, n, equal_res, worst_m, worst_dy, verdict))
            base_n, base_score = fit_base(values)
            print("       base fit: n=%s explains %.0f%% of %d values"
                  % (base_n, 100.0 * base_score, len(values)))
            if verdict == "DYADIC":
                total_dyadic += 1
            elif verdict.startswith("EQUAAL"):
                total_equal += 1
        if len(us) <= 12:
            print("   u values: " + ", ".join("%.6f" % u for u in us))
        if len(vs) <= 12:
            print("   v values: " + ", ".join("%.6f" % v for v in vs))
    print("\nsum: %d axes dyadic, %d axes n-equal" % (total_dyadic, total_equal))
    return 0


if __name__ == "__main__":
    sys.exit(main())

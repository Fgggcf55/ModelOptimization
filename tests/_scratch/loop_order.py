"""Where the reference's loops *start* -- the one thing geometry cannot tell us.

Section 44.5 left one freedom: which member of a class of centres is drawn.  Six
geometric picks top out at 9 of 12, so the choice must come from the order the
edges are stored in, which is the order ``TessellateWithQuads`` walks them.  That
order is not visible in the UV coordinates but it *is* visible in the STEP file:
each ``FACE_BOUND`` lists its ``ORIENTED_EDGE``s in storage order, and the first
one names the vertex the loop starts at.

This reads that start vertex for every loop of the plate face, so that "which
member of a class" can be asked as "which slot starts at its left edge" rather
than "which slot is leftmost" -- two questions that look identical in UV and are
not identical in the file.

    ./runtime/python.exe tests/_scratch/loop_order.py
    ./runtime/python.exe tests/_scratch/loop_order.py --face 289
"""

import re
import sys

STEP = "D:/moi_capture/p04.stp"
RECORD = re.compile(r"\s*#(\d+)\s*=\s*([A-Z_0-9]+)\s*\((.*)\)\s*$", re.S)


def load(path=STEP):
    """Records end at ';', so split there -- a bound list may wrap mid-list."""
    text = open(path, "r", encoding="latin-1").read()
    ents = {}
    for chunk in text.split(";"):
        m = RECORD.match(chunk)
        if m:
            ents[int(m.group(1))] = (m.group(2), m.group(3))
    return ents


def refs(s):
    return [int(x) for x in re.findall(r"#(\d+)", s)]


def arglist(s):
    """Split a STEP argument list at top level."""
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    out.append(cur.strip())
    return out


def point(ents, pid):
    typ, args = ents[pid]
    assert typ == "CARTESIAN_POINT", typ
    nums = arglist(args)[1]
    nums = [float(x) for x in nums.strip("() ").split(",")]
    return tuple(nums)


def vertex(ents, vid):
    typ, args = ents[vid]
    assert typ == "VERTEX_POINT", typ
    return point(ents, refs(arglist(args)[1])[0])


def loop_start(ents, lid):
    """(start point, edge count) of an EDGE_LOOP, in storage order."""
    typ, args = ents[lid]
    assert typ == "EDGE_LOOP", typ
    ids = refs(arglist(args)[1])
    if not ids:
        return None, 0
    otyp, oargs = ents[ids[0]]
    assert otyp == "ORIENTED_EDGE", otyp
    parts = arglist(oargs)
    same = ".T." in parts[4]
    etyp, eargs = ents[refs(parts[3])[0]]
    assert etyp == "EDGE_CURVE", etyp
    eparts = arglist(eargs)
    v = refs(eparts[1])[0] if same else refs(eparts[2])[0]
    return vertex(ents, v), len(ids)


def faces(ents):
    """Every ADVANCED_FACE in file order, with its bounds in file order."""
    out = []
    for eid in sorted(ents):
        typ, args = ents[eid]
        if typ != "ADVANCED_FACE":
            continue
        bounds = refs(arglist(args)[1])
        loops = []
        for b in bounds:
            btyp, bargs = ents[b]
            if btyp != "FACE_BOUND":
                continue
            loops.append(refs(arglist(bargs)[1])[0])
        out.append((eid, loops))
    return out


def main():
    ents = load()
    fs = faces(ents)
    print("%d ADVANCED_FACEs, %d loops in the file"
          % (len(fs), sum(len(l) for _, l in fs)))

    want = None
    if "--face" in sys.argv:
        want = int(sys.argv[sys.argv.index("--face") + 1])

    # File order is OCP's face index -- checked: file index 288 carries 25 bounds
    # and the loops' edge counts match face_loops(288) exactly.
    pick = 288 if len(fs) > 288 else max(range(len(fs)), key=lambda i: len(fs[i][1]))
    eid, loops = fs[pick]
    print("\nlargest face: #%d at index %d, %d bounds" % (eid, pick, len(loops)))
    if want is not None:
        print("  (asked for index %d: %s)" % (want, "same" if want == pick else "DIFFERENT"))
        eid, loops = fs[want]

    rows = []
    for i, lid in enumerate(loops):
        p, n = loop_start(ents, lid)
        rows.append((i, lid, n, p))

    print("\n  %-4s %-6s %-4s %-30s" % ("idx", "loop", "n", "start point (x, y, z)"))
    for i, lid, n, p in rows:
        print("  %-4d #%-5d %-4d %s" % (i, lid, n,
                                        "(%.2f, %.2f, %.2f)" % p if p else "--"))

    # Correlate with the UV boxes the other scripts use: the start point tells us
    # which corner of the opening the loop begins at.
    sys.path.insert(0, "app")
    sys.path.insert(0, "tests/_scratch")
    import numpy as np

    import arc_recursion as ar
    import cut_model as cm
    import line_class as lc
    from OCP.STEPControl import STEPControl_Reader
    from OCP.gp import gp_Pnt
    from forgebridge import cad_cells as cc

    reader = STEPControl_Reader()
    reader.ReadFile(STEP)
    reader.TransferRoots()
    entries, _ = cc._faces(reader.OneShape(), tolerant=True)
    surf = entries[288][0]

    def uv_of(p):
        out = cc._plane_uv(surf, np.asarray([p], dtype=float))
        return float(out[0][0]), float(out[0][1])

    region = ar.load(288)
    boxes = lc.openings(region)
    cls = lc.classes(boxes)
    ref_u = sorted({round(u, 1) for u, _, _ in cm.VERTICALS})
    member_of = {}
    for gi, g in enumerate(cls):
        for o in g:
            member_of[o["ring"]] = gi + 1

    print("\n  file order -> UV, the class it belongs to, and whether it is drawn:")
    print("  %-4s %-4s %-8s %-16s %-6s %-6s %s"
          % ("idx", "n", "ring", "u box", "class", "drawn", "loop starts at"))
    drawn = []
    for i, lid, n, p in rows:
        if n < 4 or p is None:
            continue
        u, v = uv_of(p)
        near = None
        for o in boxes:
            if o["u0"] - 2 <= u <= o["u1"] + 2 and o["v0"] - 2 <= v <= o["v1"] + 2:
                near = o
                break
        if near is None:
            print("  %-4d %-4d %-8s %-16s %-6s %-6s (%.1f, %.1f) no opening"
                  % (i, n, "-", "-", "-", "-", u, v))
            continue
        du = u - near["u0"]
        dv = v - near["v0"]
        side = ("left" if du < 1.5 else "right" if du > near["u1"] - near["u0"] - 1.5
                else "mid")
        vert = ("low" if dv < 1.5 else "high" if dv > near["v1"] - near["v0"] - 1.5
                else "mid")
        hit = any(abs(near["uc"] - r) <= 0.6 for r in ref_u)
        if hit:
            drawn.append(near["ring"])
        print("  %-4d %-4d %-8d %7.1f..%-7.1f %-6d %-6s %s-%s"
              % (i, n, near["ring"], near["u0"], near["u1"],
                 member_of.get(near["ring"], 0), "yes" if hit else "no", vert, side))

    # If the choice inside a class is "the first in file order", the drawn member
    # of each class is simply its earliest loop.
    print("\n  first in file order per class, against what is drawn:")
    first = {}
    for i, lid, n, p in rows:
        if n < 4 or p is None:
            continue
        u, v = uv_of(p)
        for o in boxes:
            if o["u0"] - 2 <= u <= o["u1"] + 2 and o["v0"] - 2 <= v <= o["v1"] + 2:
                g = member_of.get(o["ring"], 0)
                if g and g not in first:
                    first[g] = o["ring"]
                break
    ok = sum(1 for g, r in sorted(first.items())
             if any(abs(next(o["uc"] for o in boxes if o["ring"] == r) - x) <= 0.6
                    for x in ref_u))
    n_g = len(first)
    print("    %d of %d classes start at a drawn opening" % (ok, n_g))
    print("    drawn openings by file index: %s"
          % ", ".join("%d" % r for r in sorted(drawn)))


if __name__ == "__main__":
    main()

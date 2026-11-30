"""Read the STEP file's own entity order: which edge starts each loop?

The tie that decides the cuts cannot be broken geometrically (six conflicts, three
each way), so it has to be the order of the face's edge array -- and that order
is whatever the importer built.  OCC normalises every opening's wire to start at
the same place (all twelve lower openings come back as arc, flat, arc, flat...),
so OCC cannot tell us what MoI saw.  The STEP file can: each EDGE_LOOP lists its
ORIENTED_EDGEs in the order they were written, and an importer that keeps that
order will start at a different edge for openings that were modelled separately.

This dumps, for one face, every loop in file order: the plane-space rectangle of
the loop, and the first edge of the loop that is a flat side, together with the
direction of the cut its midpoint would give (a side parallel to x has its normal
along y, so it cuts horizontally).

    python tests/_scratch/step_order.py
"""
import re
import sys

import numpy as np

STEP = "D:/moi_capture/p04.stp"


def entities(path):
    text = open(path, encoding="utf-8", errors="ignore").read()
    body = text[text.index("DATA;") + 5:text.rindex("ENDSEC;")]
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    body = re.sub(r"'(?:[^']|'')*'", "''", body)      # blank out strings
    out = {}
    for chunk in body.split(";"):
        chunk = chunk.strip()
        if not chunk or not chunk.startswith("#"):
            continue
        head, _, rest = chunk.partition("=")
        try:
            ident = int(head.strip()[1:])
        except ValueError:
            continue
        rest = rest.strip()
        name, _, args = rest.partition("(")
        args = args.rstrip()
        if args.endswith(")"):
            args = args[:-1]                 # the entity's own closing paren
        out[ident] = (name.strip(), split_args(args))
    return out


def split_args(text):
    """Split an argument list on top-level commas (lists nest)."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            out.append(text[start:i])
            start = i + 1
    tail = text[start:]
    if tail.strip():
        out.append(tail)
    return out


def refs(entity):
    """Every #id inside the arguments, in order (lists are flattened)."""
    return [int(m) for m in re.findall(r"#(\d+)", ",".join(entity[1]))]


def numbers(entity, count):
    """The leading numeric arguments, e.g. a CARTESIAN_POINT's coordinates."""
    text = re.sub(r"#\d+", " ", ",".join(entity[1]))
    vals = [float(m) for m in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[Ee][-+]?\d+)?",
                                         text)]
    return vals[:count]


def point(db, ident):
    name, _ = db[ident]
    if name == "VERTEX_POINT":
        return point(db, refs(db[ident])[0])
    if name == "CARTESIAN_POINT":
        return np.array(numbers(db[ident], 3))
    return None


def direction(db, ident):
    return np.array(numbers(db[ident], 3))


def place(db, ident):
    """(origin, x, y, z) of an AXIS2_PLACEMENT_3D."""
    r = refs(db[ident])
    origin = point(db, r[0])
    axis = direction(db, r[1]) if len(r) > 1 else np.array([0.0, 0.0, 1.0])
    ref = direction(db, r[2]) if len(r) > 2 else np.array([1.0, 0.0, 0.0])
    axis = axis / max(float(np.linalg.norm(axis)), 1e-12)
    ref = ref - axis * float(np.dot(ref, axis))
    ref = ref / max(float(np.linalg.norm(ref)), 1e-12)
    y = np.cross(axis, ref)
    return origin, ref, y, axis


def main():
    db = entities(STEP)
    best = None
    for ident, ent in db.items():
        if ent[0] != "ADVANCED_FACE":
            continue
        r = refs(ent)
        if len(r) < 3:
            continue
        surface = r[-1]
        if db.get(surface, ("",))[0] != "PLANE":
            continue
        bounds = [refs(db[b])[-1] for b in r[:-1]
                  if db.get(b, ("",))[0] in ("FACE_OUTER_BOUND", "FACE_BOUND")]
        if len(bounds) < 20:
            continue
        origin, xd, yd, _ = place(db, refs(db[surface])[-1])
        span = None
        for loop in bounds:
            box = loop_box(db, loop, origin, xd, yd)
            if box is None:
                continue
            w, h = box[1] - box[0], box[3] - box[2]
            if span is None or w * h > span[0]:
                span = (w * h, w, h, ident)
        # the biggest outline wins: that is the 425 x 73.5 face the cuts are on
        if span is not None and (best is None or span[0] > best[4][0]):
            best = (len(bounds), ident, bounds, (origin, xd, yd), span)
    if best is None:
        print("no plane face with 20+ openings")
        return
    count, ident, bounds, frame, span = best
    origin, xd, yd = frame
    print("face #%d  %d bounds  outer %.1f x %.1f" % (ident, count, span[1], span[2]))
    rows = []
    for loop in bounds:
        rep = loop_report(db, loop, origin, xd, yd)
        if rep[0] is not None:
            rows.append(rep)
    rows.sort(key=lambda r: (round(r[0][2], 1), round(r[0][0], 1)))
    print("%-30s %2s %-4s %-9s %s" % ("loop box", "n", "1st", "cut", "edges"))
    for box, n, first, mid, cut, tokens in rows:
        print("u %7.2f..%7.2f v %6.2f..%6.2f %2d %-4s %-9s %s"
              % (box[0], box[1], box[2], box[3], n, first or "-", cut, tokens))


def loop_box(db, loop, origin, xd, yd):
    r = refs(db[loop])
    pts = []
    for oe in r:
        curve = refs(db[oe])
        if not curve:
            continue
        for v in refs(db[refs(db[curve[0]])[0]])[-2:]:
            p = point(db, v)
            if p is not None:
                pts.append(p)
    if len(pts) < 3:
        return None
    q = np.asarray(pts) - origin
    u, v = q @ xd, q @ yd
    return (u.min(), u.max(), v.min(), v.max())


def curve_of(db, ident, depth=0):
    """Follow SURFACE_CURVE / SEAM_CURVE / TRIMMED_CURVE down to the 3D curve."""
    if depth > 6:
        return None
    ent = db.get(ident)
    if ent is None:
        return None
    if ent[0] in ("LINE", "CIRCLE", "ELLIPSE", "B_SPLINE_CURVE_WITH_KNOTS",
                  "B_SPLINE_CURVE"):
        return ident
    r = refs(ent)
    for q in r:
        got = curve_of(db, q, depth + 1)
        if got is not None:
            return got
    return None


def loop_report(db, loop, origin, xd, yd):
    """One loop: its box, and the ordered edges as tokens.

    A token is `.` for any edge, `H` for a flat side whose direction is along x
    (so its midpoint normal points along y and the cut would be horizontal) and
    `V` for one along y; a trailing `a` marks an arc.
    """
    r = refs(db[loop])
    box = loop_box(db, loop, origin, xd, yd)
    tokens, lens, first, mid, cut = [], [], None, None, "-"
    for oe in r:
        ec = refs(db[oe])[0]
        edge = db[ec]
        verts = refs(edge)[:2]
        pa, pb = point(db, verts[0]), point(db, verts[1])
        if pa is None or pb is None:
            tokens.append("?")
            continue
        da, db_ = pa - origin, pb - origin
        ua, va = float(da @ xd), float(da @ yd)
        ub, vb = float(db_ @ xd), float(db_ @ yd)
        length = float(np.hypot(ub - ua, vb - va))
        kind = db[curve_of(db, so_curve(edge)) or 0][0] if curve_of(db, so_curve(edge)) else "?"
        arc = "CIRCLE" in kind or "B_SPLINE" in kind or "ELLIPSE" in kind
        tok = "."
        if not arc:
            along_x = abs(ub - ua) > abs(vb - va)
            tok = "H" if along_x else "V"
            if abs(length - 11.4) < 0.2 and first is None:
                first = tok
                mid = np.array([0.5 * (ua + ub), 0.5 * (va + vb)])
                cut = ("H v=%.1f" % mid[1]) if along_x else ("V u=%.1f" % mid[0])
        tokens.append(tok + ("a" if arc else ""))
        lens.append("%.2f" % length)
    return box, len(r), first, mid, cut, " ".join(tokens)


def so_curve(edge):
    """The geometry ref of an EDGE_CURVE (name, v1, v2, curve, same_sense)."""
    r = refs(edge)
    return r[2] if len(r) >= 3 else None


if __name__ == "__main__":
    sys.exit(main())

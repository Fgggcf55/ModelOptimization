"""Put the whole face together: rows, classes, spans and lengths in one pass.

Every piece of this is already established on its own -- section 43 gives the row
middles, section 44.2 gives the vertical positions (one per class of u centres),
44.7 gives the span rule and 44.6 the length rule.  What has never been done is
running them *together* on a face nobody tuned them on.  That is the only number
that says how far the reconstruction actually is: a rule that reproduces the one
face it was read off is a consistency check, a rule that reproduces the k ladder
is a model.

The order below is fixed and never iterated, because iterating spans against
lengths settles on the wrong fixed point (section 44.9): spans are taken first
with every vertical full height, then the lengths that follow from those spans,
and that is the end of it.  One consequence is visible on face 288 and recorded
rather than patched: the upper row comes out 234.5..278 where the reference has
164.5..222 and 234.5..344.5, which costs two cells.

    ./runtime/python.exe tests/_scratch/layout.py            face 288
    ./runtime/python.exe tests/_scratch/layout.py --ladder   all 24 rungs
"""

import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar
import cut_model as cm
import line_class as lc
import row_walk as rw

LADDER = "D:/moi_capture/_oracle/k_ladder.json"


def class_positions(boxes):
    """One u per class of centres -- which member is drawn does not matter here."""
    cls = lc.classes(boxes)
    return sorted(round(g[0]["uc"], 1) for g in cls), cls


def build(boxes, verticals, horizontals):
    try:
        _, faces, _ = cm.build(vertical=verticals, horizontal=horizontals)
    except Exception as e:
        return None, repr(e)
    return faces, None


def layout(region, verbose=False):
    """A cut set from the geometry alone, in one fixed order."""
    rows = rw.predict(region)
    opens = lc.openings(region)
    frame = rows["frame"]
    floor, top = frame[2], frame[3]
    bands = sorted(g["mid"] for g in rows["cuts"])
    if not bands:
        return None

    us, cls = class_positions(opens)

    # Where a lower-row opening put a vertical, and where the rows divide high
    # from low: a vertical made by a low opening is the one a row can swallow.
    mid = 0.5 * (bands[0] + bands[-1]) if len(bands) > 1 else 0.5 * (floor + top)
    low_u = {round(o["uc"], 1) for o in opens if 0.5 * (o["v0"] + o["v1"]) < mid}

    full = [(u, floor, top) for u in us]
    spans = []
    for v in bands:
        spans += [(v, a, b) for a, b in lc.row_spans(opens, full, v)]

    vv = []
    for u in us:
        stop = top
        if u in low_u:
            for v, a, b in spans:
                if a + 1e-6 < u < b - 1e-6:
                    stop = min(stop, v)
        vv.append((u, floor, stop))
    vv.sort()

    # The spans are fixed by the full-height picture, so the segments that the
    # short verticals no longer cross have to be merged back into one.
    merged = []
    for v, a, b in sorted(spans):
        if merged and abs(merged[-1][0] - v) < 1e-6 and abs(merged[-1][2] - a) < 1e-6:
            merged[-1] = (v, merged[-1][1], b)
        else:
            merged.append((v, a, b))
    hh = merged

    faces, err = build(opens, vv, hh)
    return dict(bands=bands, verticals=vv, horizontals=hh, faces=faces, err=err,
                classes=len(cls), low_u=low_u, frame=(floor, top))


def box(q):
    return (round(float(q[:, 0].min()), 1), round(float(q[:, 0].max()), 1),
            round(float(q[:, 1].min()), 1), round(float(q[:, 1].max()), 1))


def report(region, tag, want=None):
    out = layout(region)
    if out is None:
        print("  %-10s no rows" % tag)
        return
    n = len(out["faces"]) if out["faces"] is not None else "err"
    line = ("  %-10s %2d classes -> %2d V + %2d H -> %s cells"
            % (tag, out["classes"], len(out["verticals"]),
               len(out["horizontals"]), n))
    if want is not None:
        line += "   MoI %2d  %+d" % (want, (n - want) if isinstance(n, int) else 0)
    print(line)
    if out["err"]:
        print("      %s" % out["err"])
    return out


def main():
    region = ar.load(288)
    out = report(region, "face 288", 18)
    print("    rows at   %s" % ", ".join("%.1f" % v for v in out["bands"]))
    print("    verticals %s" % ", ".join(
        "%.1f%s" % (u, "" if b > 74.5 else "..%.1f" % b) for u, a, b in out["verticals"]))
    print("    horizontals %s" % "; ".join("%.1f: %.1f..%.1f" % h for h in out["horizontals"]))
    ref = cm.reference_cells()
    if out["faces"] is not None:
        ours = {box(f) for f in out["faces"]}
        wanted = {box(q) for q in ref}
        print("    extents matched %d / %d" % (len(ours & wanted), len(wanted)))

    if "--ladder" not in sys.argv:
        return

    data = json.load(open(LADDER))
    keys = sorted((k for k in data if k[2:].isdigit()), key=lambda s: int(s[2:]))
    print("\nladder: the same four rules, run blind on each rung")
    print("  %-4s %-8s %-22s %s" % ("k", "MoI", "ours", "diff / why"))
    ok = 0
    tot = 0
    for key in keys:
        k = int(key[2:])
        want = data[key]["cells"]
        reg = rw.first_k(region, k)
        out = layout(reg)
        if out is None or out["faces"] is None:
            print("  %-4d %2d       %-22s %s" % (k, want, "no layout", out["err"] if out else ""))
            continue
        n = len(out["faces"])
        tot += 1
        ok += 1 if n == want else 0
        why = ""
        if n != want:
            why = "%d V, %d H" % (len(out["verticals"]), len(out["horizontals"]))
        print("  %-4d %2d       %2d cells (%2d V %2d H)  %+d %s"
              % (k, want, n, len(out["verticals"]), len(out["horizontals"]), n - want, why))
    print("\n  exact on %d of %d rungs" % (ok, tot))


if __name__ == "__main__":
    main()

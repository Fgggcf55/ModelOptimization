"""Orders, sampled: how many reach the reference, and what do they share?

Exhaustive search is out of reach -- the state is the whole region geometry, so
memoisation barely helps and the tree runs past twenty thousand states before the
twelfth line is placed.  But the question does not need every order.  It needs two
things: roughly how many reach the reference, and what the ones that do have in
common.

This samples orders uniformly and records three things per sample: the cell count,
the cells the reference has, and -- per line -- the extent actually drawn.  The
extent is the union of the regions the half-plane split, so it is measured rather
than assumed, which is the whole point: a vertical drawn before the row runs to
the top and one drawn after it stops at the notch.

From the samples two claims can then be read off:

  * every order that reaches the reference satisfies, or does not satisfy, each of
    the 14*13 ordered pairs -- the pairs satisfied by all of them are the partial
    order the drawing is forced to follow;
  * if that partial order also *suffices*, then the rule is the partial order and
    the impossibility results in sections 48-51 stop mattering, because nothing
    about the final shape had to be judged.

    ./runtime/python.exe tests/_scratch/order_sample.py 400
"""

import json
import random
import sys
from collections import defaultdict

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import replay as rp  # noqa: E402

LINES = [("V", u) for u, _a, _b in cm.VERTICALS] + \
        [("H", v) for v in sorted({v for v, _a, _b in cm.HORIZONTALS}, reverse=True)]
NAMES = ["%s%.0f" % (a, p) if abs(p - round(p)) < 1e-9 else "%s%.1f" % (a, p)
         for a, p in LINES]
WANT = rp.ref_boxes()


def rbox(region):
    us = [ring["pts"][:, 0] for ring in region]
    vs = [ring["pts"][:, 1] for ring in region]
    return (min(float(p.min()) for p in us), max(float(p.max()) for p in us),
            min(float(p.min()) for p in vs), max(float(p.max()) for p in vs))


def apply_tracked(regions, pos, axis):
    """rp.apply_line, but it reports the span of every region it split."""
    spans = []
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        m = np.array([pos, 0.0]) if axis == "V" else np.array([0.0, pos])
        d = np.array([0.0, 1.0]) if axis == "V" else np.array([1.0, 0.0])
        left, right = ar.split_region(region, m, d)
        if not left or not right:
            continue
        b = rbox(region)
        regions.pop(k)
        regions.extend([left, right])
        spans.append((b[2], b[3]) if axis == "V" else (b[0], b[1]))
    if not spans:
        return None
    return (round(min(a for a, _ in spans), 2), round(max(b for _, b in spans), 2))


def run(order, region):
    regions = [region]
    extents = {}
    for idx in order:
        axis, pos = LINES[idx]
        e = apply_tracked(regions, pos, axis)
        extents[NAMES[idx]] = e
    cells = len(regions)
    boxes = {rp.box(r) for r in regions}
    return dict(cells=cells, hit=len(boxes & WANT), extra=len(boxes - WANT),
                extents=extents)


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    region = ar.load(288)
    rng = random.Random(20261201)
    base = list(range(len(LINES)))

    rows = []
    for i in range(n):
        order = base[:]
        rng.shuffle(order)
        try:
            rows.append((order, run(order, region)))
        except Exception as exc:                      # noqa: BLE001
            print("  !! %s" % exc)
        if (i + 1) % 50 == 0:
            print("  %d sampled" % (i + 1), flush=True)

    exact = [(o, r) for o, r in rows if r["cells"] == 18 and r["hit"] == 18]
    print("\n  %d orders sampled; %d give 18 cells and 18/18 extents"
          % (len(rows), len(exact)))
    hist = defaultdict(int)
    for _o, r in rows:
        hist[(r["cells"], r["hit"])] += 1
    print("  (cells, extents hit) histogram, top 10:")
    for k in sorted(hist, key=lambda k: -hist[k])[:10]:
        print("    cells %2d  hit %2d/18  %4d orders" % (k[0], k[1], hist[k]))

    if not exact:
        return

    # which ordered pairs do all of them satisfy
    forced = []
    for a in range(len(LINES)):
        for b in range(len(LINES)):
            if a == b:
                continue
            if all(o.index(a) < o.index(b) for o, _r in exact):
                forced.append((NAMES[a], NAMES[b]))
    print("\n  precedence forced in every one of the %d orders:" % len(exact))
    for a, b in forced:
        print("    %-8s before %-8s" % (a, b))
    if not forced:
        print("    (none)")

    # per-line extent among the exact orders
    print("\n  extent drawn, over the exact orders:")
    for idx, name in enumerate(NAMES):
        spans = {tuple(r["extents"][name]) for _o, r in exact
                 if r["extents"].get(name)}
        if len(spans) == 1:
            lo, hi = next(iter(spans))
            print("    %-8s always %6.1f .. %6.1f" % (name, lo, hi))
        else:
            print("    %-8s varies: %s" % (name, sorted(spans)))

    json.dump(dict(
        forced=forced,
        exact=[[NAMES[i] for i in o] for o, _r in exact],
        extents=[r["extents"] for _o, r in exact],
    ), open("D:/moi_capture/_oracle/order_sample.json", "w"), indent=1)
    print("\n  wrote D:/moi_capture/_oracle/order_sample.json")


if __name__ == "__main__":
    main()

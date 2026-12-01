"""Row walk: make rows, do not pick lines.

Section 42.6 closed the "pick the line with MoI's cost" road -- on a flat face the
tessellation callback is 0, so the cost is a constant on 75 of the 91 candidates
and the array decides.  Section 42.8 then showed the horizontal cuts cannot be a
feature of one opening: a lone hole paves into two cells with no horizontal cut
at all, and the first horizontal cut only appears at k=5.

So the horizontal cuts are made by *rows*.  This file walks the outer loop once
and asks, for every step along it, "is there still an opening in the way?"  The
answer changes only where an opening starts or ends, and where no opening is left
the walk has nothing to go round -- that is where a row closes.

A row closes at the *middle of the band the openings occupy*, not at the band's
edge.  Why is visible on the face itself: the upper row of rounded squares is
16.4 thick against a plate 73.5 thick, so there is no room for a row above and a
row below -- one row takes the whole band and closes through its middle.  The
same holds for the lower row of 68-point slots (15.4 thick).  A cut through the
middle of an opening is also what section 21.1 measured from the other side: a
cut through an opening comes out as two segments, one on each side of it, which
is exactly a row boundary landing in the middle of the opening.

The one thing that can stop a row is a band thicker than the space on *both* of
its sides: that is a wall, the walk goes round it on each side, and its middle
never becomes a cut.  On face 288 exactly one band is a wall -- ring 9, 60 thick
with 6.0 and 7.5 of space beside it -- and exactly one row middle the reference
never cuts.  They are the same ring.

What this file prints, in order:

  1. the walk -- the outer loop's four sides, and for each side the openings that
     lean on it, in the order the walk meets them (``--walk``);
  2. the rows -- for each side whose walk runs along u, every band with its
     thickness, the gaps beside it, the width of plate it covers and its verdict;
  3. the audit -- the reference's four horizontal cuts (15.7 / 20.7 / 41.6 /
     55.8) against those rows;
  4. ``--ladder`` -- the same rule run on "outer + the first k holes" against
     MoI's own k ladder (``D:/moi_capture/_oracle/k_ladder.json``), which is a
     prediction, not a fit: the rule is fixed before the ladder is read.

Only horizontal cuts are made here.  The vertical ones are the same walk run
across the other axis and are deliberately left out (section 42.9).

    python tests/_scratch/row_walk.py
    python tests/_scratch/row_walk.py --walk
    python tests/_scratch/row_walk.py --ladder
    python tests/_scratch/row_walk.py --face X.stp --index 0
"""
import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np

import arc_recursion as ar
import first_fit6 as ff6

# the four horizontal cuts the reference makes on face 288 (section 42.7)
REF_H = [15.7, 20.7, 41.6, 55.8]
MATCH = 1.0          # a middle within 1 mm of a reference cut is the same line
LADDER = "D:/moi_capture/_oracle/k_ladder.json"


def frame_of(pts):
    """The outer loop as a box -- on face 288 it is exactly four axis-aligned edges."""
    p = np.asarray(pts, float)
    return (float(p[:, 0].min()), float(p[:, 0].max()),
            float(p[:, 1].min()), float(p[:, 1].max()))


def openings(region):
    """Every inner loop as its bounding box in uv, plus the outer loop's points."""
    outer = ff6.outer_index(region)
    out = []
    for i, ring in enumerate(region):
        if i == outer:
            continue
        p = ring["pts"]
        out.append(dict(ring=i,
                        u0=float(p[:, 0].min()), u1=float(p[:, 0].max()),
                        v0=float(p[:, 1].min()), v1=float(p[:, 1].max()),
                        n=len(p)))
    return out, region[outer]["pts"]


def sides(frame):
    """The four sides, in walk order (counter-clockwise from the lower-left).

    Each side carries its own coordinate (s, along the walk), the direction it
    pushes into the material, and the depth of the opposite wall, which is what
    ``far`` means everywhere below.
    """
    u0, u1, v0, v1 = frame
    return [
        dict(name="bottom", at="v=%.2f" % v0, axis="u", lo=u0, hi=u1, into=+1,
             base=v0, far=v1 - v0),
        dict(name="right", at="u=%.2f" % u1, axis="v", lo=v0, hi=v1, into=-1,
             base=u1, far=u1 - u0),
        dict(name="top", at="v=%.2f" % v1, axis="u", lo=u0, hi=u1, into=-1,
             base=v1, far=v1 - v0),
        dict(name="left", at="u=%.2f" % u0, axis="v", lo=v0, hi=v1, into=+1,
             base=u0, far=u1 - u0),
    ]


def band_of(o, side):
    """The opening as the walk sees it: [s0, s1] along the side, [d0, d1] deep."""
    if side["axis"] == "u":
        s0, s1 = o["u0"], o["u1"]
        if side["into"] > 0:                      # bottom: depth grows with v
            d0, d1 = o["v0"] - side["base"], o["v1"] - side["base"]
        else:                                     # top: depth grows downward
            d0, d1 = side["base"] - o["v1"], side["base"] - o["v0"]
    else:
        s0, s1 = o["v0"], o["v1"]
        if side["into"] > 0:                      # left: depth grows with u
            d0, d1 = o["u0"] - side["base"], o["u1"] - side["base"]
        else:                                     # right: depth grows leftward
            d0, d1 = side["base"] - o["u1"], side["base"] - o["u0"]
    return float(s0), float(s1), float(d0), float(d1)


def walk(opens, frame):
    """Walk the outer loop once and hand each opening to the side it leans on.

    An opening belongs to the side the walk meets it against: a slot 6.5 above the
    bottom edge is the bottom side's business, a rounded square 11 below the top
    edge is the top's.  Openings that lean on two sides at once are counted rather
    than resolved -- that is where a row and a column meet, and guessing would
    hide it.
    """
    out = []
    for side in sides(frame):
        mine = []
        for o in opens:
            dists = [band_of(o, s)[2] for s in sides(frame)]
            nearest = min(dists)
            if band_of(o, side)[2] > nearest + 1e-9:
                continue
            s0, s1, d0, d1 = band_of(o, side)
            mine.append(dict(o=o, s0=s0, s1=s1, d0=d0, d1=d1,
                             ties=sum(1 for v in dists if v <= nearest + 6.0)))
        mine.sort(key=lambda m: (m["s0"], m["s1"]))
        out.append(dict(side=side, mine=mine))
    return out


def band_table(mine, side):
    """每条孔带:厚度、两侧的空白(沿深度方向)、以及行能不能把它吞掉.

    行只在还有空间展开的那一侧存在. 一个孔带比它两侧的空白都厚,就是一堵墙:
    两边各自收行,谁都不穿过它,它的中点也就永远变不成切线. 反过来,只要有一侧
    的空白比它厚,行就会从那一侧压过来,收在孔带的正中间 -- 孔带比一行还薄,
    与其在它上下各留一条铺不开的窄边,不如一行把它整个吃进去.
    """
    out = []
    for m in mine:
        s0, s1, d0, d1 = m["s0"], m["s1"], m["d0"], m["d1"]
        # only openings sharing some of this one's length can be above or below it
        near = [o for o in mine
                if o is not m and min(s1, o["s1"]) > max(s0, o["s0"]) + 1e-9]
        below = max([o["d1"] for o in near if o["d1"] <= d0 + 1e-9] + [0.0])
        above = min([o["d0"] for o in near if o["d0"] >= d1 - 1e-9] + [side["far"]])
        h = d1 - d0
        out.append(dict(side=side["name"], ring=m["o"]["ring"], u0=s0, u1=s1,
                        mid=side["base"] + side["into"] * 0.5 * (d0 + d1),
                        thick=h, below=d0 - below, above=above - d1,
                        wall=h > max(d0 - below, above - d1)))
    return out


def merge(bands, tol=0.6):
    """Middles closer than ``tol`` are one line -- ring 1 sits 0.5 off the squares."""
    groups = []
    for b in sorted(bands, key=lambda b: b["mid"]):
        if groups and b["mid"] - groups[-1][-1]["mid"] <= tol:
            groups[-1].append(b)
        else:
            groups.append([b])
    out = []
    for g in groups:
        width = sum(x["u1"] - x["u0"] for x in g)
        out.append(dict(mid=sum(x["mid"] * (x["u1"] - x["u0"]) for x in g) / width,
                        thick=max(x["thick"] for x in g), below=min(x["below"] for x in g),
                        above=min(x["above"] for x in g), width=width,
                        rings=sorted(x["ring"] for x in g),
                        sides=sorted({x["side"] for x in g}),
                        wall=all(x["wall"] for x in g)))
    return out


def predict(region, tol=0.6):
    """The rows of a face: every band middle, and which of them are walls."""
    opens, outer = openings(region)
    frame = frame_of(outer)
    steps = walk(opens, frame)
    bands, cols = [], []
    for st in steps:
        side = st["side"]
        if side["axis"] == "u":
            bands += band_table(st["mine"], side)
        else:
            cols.append(dict(side=side["name"], at=side["at"], n=len(st["mine"])))
    groups = merge(bands, tol)
    return dict(frame=frame, steps=steps, opens=opens, bands=bands,
                groups=groups, cols=cols,
                cuts=[g for g in groups if not g["wall"]],
                walls=[g for g in groups if g["wall"]])


def first_k(region, k):
    """The face with only the first k inner loops -- k_ladder.py's own recipe."""
    outer = ff6.outer_index(region)
    inner = [r for i, r in enumerate(region) if i != outer]
    return [region[outer]] + inner[:k]


def ladder(region, path=LADDER):
    """Run the rule on "outer + the first k holes" and score it against MoI.

    Two kinds of horizontal cut turn up on the ladder and they are scored apart:

      * a *row middle* -- the band is thin enough for a row to take it in, so the
        row closes through its middle (55.8 from k=5, 15.7 from k=15);
      * an *opening edge* -- the band is too thick to take in, so the row closes
        against its wall instead (4.0 / 36.4 at k=12 are ring 12's own edges,
        40.7 / 70.9 at k=14 are rings 10/11's).

    The rule here predicts middles only.  An edge is therefore reported as such,
    not counted as a hit: the point of the ladder is to see which of the two MoI
    picks, not to let either count for the other.
    """
    data = json.load(open(path))
    keys = sorted(k for k in data if k.startswith("k_") and k[2:].isdigit())
    full = predict(region)
    v0, v1 = full["frame"][2], full["frame"][3]
    print("\nladder: the rule run on the first k holes, against MoI's own result")
    print("  %-3s %-6s %-26s %-34s %s"
          % ("k", "cells", "MoI's cuts (abs v)", "row middles (nothing merged)", "match"))
    tot_hit = tot = 0
    for key in keys:
        k = int(key[2:])
        got = predict(first_k(region, k), tol=0.0)
        # k_ladder records the short edge flipped: absolute v = v1 - recorded
        mo = sorted(v1 - x for x in data[key]["v"] if v0 + 0.5 < v1 - x < v1 - 0.5)
        mids = sorted(g["mid"] for g in got["cuts"])
        edges = []
        for o in got["opens"]:
            edges += [(o["v0"], o["ring"]), (o["v1"], o["ring"])]
        marks = []
        for m in mo:
            if any(abs(m - g) <= MATCH for g in mids):
                marks.append("middle")
                tot_hit += 1
            else:
                e, ring = min(edges, key=lambda t: abs(t[0] - m))
                marks.append("edge r%d" % ring if abs(e - m) <= MATCH else "??")
        tot += len(mo)
        print("  %-3d %-6d %-26s %-34s %s"
              % (k, data[key]["cells"],
                 ", ".join("%.1f" % m for m in mo) if mo else "--",
                 ", ".join("%.1f" % m for m in mids) if mids else "--",
                 ", ".join(marks) if marks else "-- none"))
    print("  %d/%d of the ladder's horizontal cuts are row middles; the rest are walls"
          % (tot_hit, tot))


def main():
    face, index = None, 288
    if "--face" in sys.argv:
        face = sys.argv[sys.argv.index("--face") + 1]
    if "--index" in sys.argv:
        index = int(sys.argv[sys.argv.index("--index") + 1])
    if face:
        region = ar.load(index, path=face, pick="most_loops")
        if ff6.wideniff(region):
            region = ff6.rot90(region)
    else:
        region = ar.load(index)

    if "--ladder" in sys.argv:
        ladder(region)
        return

    p = predict(region)
    frame = p["frame"]
    print("face %s: outer u %.2f..%.2f  v %.2f..%.2f   %d openings"
          % ("%d" % index if not face else face, frame[0], frame[1], frame[2],
             frame[3], len(p["opens"])))
    print("walk: " + "   ".join("%s %s -> %d" % (st["side"]["name"], st["side"]["at"],
                                                len(st["mine"])) for st in p["steps"]))
    if "--walk" in sys.argv:
        print("\nwalk (counter-clockwise from the lower-left corner)")
        for st in p["steps"]:
            side = st["side"]
            print("  %-7s %-10s  %d openings lean on it"
                  % (side["name"], side["at"], len(st["mine"])))
            for m in st["mine"]:
                print("      ring %-3d s %7.2f..%7.2f  depth %6.2f..%6.2f  "
                      "(%d side(s) within 6 mm)" % (m["o"]["ring"], m["s0"], m["s1"],
                                                    m["d0"], m["d1"], m["ties"]))

    print("\nrows")
    for st in p["steps"]:
        side = st["side"]
        if side["axis"] != "u":
            print("  %-7s %-10s  %d openings -- columns, not rows"
                  % (side["name"], side["at"], len(st["mine"])))
            continue
        mine = [b for b in p["bands"] if b["side"] == side["name"]]
        print("  %-7s %-10s  %d openings" % (side["name"], side["at"], len(mine)))
        print("      %-7s %-10s %-16s %-9s %-3s %s"
              % ("middle", "thickness", "gaps below/above", "u width", "n", "verdict"))
        for g in merge(mine):
            print("      %-7.1f %-10.2f %6.2f / %6.2f    %8.2f  %-3d %s"
                  % (g["mid"], g["thick"], g["below"], g["above"], g["width"],
                     len(g["rings"]),
                     "wall -- thicker than both gaps" if g["wall"] else "the row takes it in"))

    edges = []
    for o in p["opens"]:
        edges += [(o["v0"], o["ring"]), (o["v1"], o["ring"])]
    print("\naudit: the reference's four horizontal cuts (section 42.7)")
    hit = 0
    for r in REF_H:
        near = min(p["groups"], key=lambda g: abs(g["mid"] - r))
        if abs(near["mid"] - r) <= MATCH:
            hit += 1
            print("  H%-6.1f row middle %6.1f   %8.1f mm of u, %2d opening(s)  "
                  "delta %.2f  same line" % (r, near["mid"], near["width"],
                                             len(near["rings"]), abs(near["mid"] - r)))
            continue
        e, ring = min(edges, key=lambda t: abs(t[0] - r))
        print("  H%-6.1f no row closes there; nearest opening edge v%.1f (ring %d)  "
              "delta %.2f  an edge, not a middle" % (r, e, ring, abs(e - r)))
    print("  %d/%d of the reference's horizontal cuts are row middles" % (hit, len(REF_H)))
    for g in p["groups"]:
        if all(abs(g["mid"] - r) > MATCH for r in REF_H):
            print("  row middle the reference never cuts: %.1f (rings %s, %s)"
                  % (g["mid"], ",".join(str(i) for i in g["rings"]),
                     "a wall" if g["wall"] else "%.1f thick" % g["thick"]))


if __name__ == "__main__":
    main()

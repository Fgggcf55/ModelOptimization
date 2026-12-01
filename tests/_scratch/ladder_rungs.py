"""How far one new opening moves the layout, measured on MoI's own k ladder.

``k_ladder.json`` holds, for k = 1..24, what MoI gives "the outer loop plus the
first k openings" (k_ladder.py builds each face and tessellates it separately).
Each rung is therefore an independent tessellation, and a line that is present
at k and absent at k+1 says nothing on its own about whether MoI cuts
incrementally -- a different face may legitimately give a different answer.

What the table does measure is *sensitivity*: the k-th opening is always taken
from the far end of the loader's order, so it never touches the lines already
there geometrically, and yet the middle moves.  Adding the 17th opening (a slot
at u 96.8..112.2) takes away the verticals at 110, 166, 304.5 and 344.5 and puts
104.5, 138, 312 and 352 in their place.  A layout with that much reach cannot be
described by "each opening brings its own line"; it has to be re-derived from the
whole boundary every time.

Reading the table: ``u lost`` are lines the previous rung had and this one does
not; ``u gained`` the reverse.  ``dc`` is the change in cell count.

    python tests/_scratch/ladder_rungs.py
    python tests/_scratch/ladder_rungs.py --quiet
"""
import json
import sys

LADDER = "D:/moi_capture/_oracle/k_ladder.json"
PLATE_V = 73.5        # k_ladder records the far edge first, so depth = 73.5 - value


def rungs(path=LADDER):
    data = json.load(open(path))
    out = []
    for key in sorted((k for k in data if k[2:].isdigit()), key=lambda s: int(s[2:])):
        e = data[key]
        out.append(dict(k=int(key[2:]), cells=e["cells"],
                        u={round(x, 1) for x in e["u"]},
                        v={round(PLATE_V - x, 1) for x in e["v"]}))
    return out


def main():
    out = rungs()
    print("%3s %5s %4s  %-26s %-34s %s"
          % ("k", "cells", "dc", "u lost", "u gained", "v lost / gained"))
    lost_u = lost_v = moves = 0
    worst = None
    for a, b in zip(out, out[1:]):
        gone, came = sorted(a["u"] - b["u"]), sorted(b["u"] - a["u"])
        gone_v, came_v = sorted(a["v"] - b["v"]), sorted(b["v"] - a["v"])
        lost_u += 1 if gone else 0
        lost_v += 1 if gone_v else 0
        moves += len(gone) + len(came)
        if worst is None or len(gone) + len(came) > len(worst[2]) + len(worst[3]):
            worst = (a, b, gone, came)
        vtxt = "-"
        if gone_v or came_v:
            vtxt = "%s / %s" % (" ".join("%.1f" % x for x in gone_v) or "-",
                                " ".join("%.1f" % x for x in came_v) or "-")
        print("%3d %5d %+4d  %-26s %-34s %s"
              % (b["k"], b["cells"], b["cells"] - a["cells"],
                 " ".join("%.1f" % x for x in gone) or "-",
                 " ".join("%.1f" % x for x in came) or "-", vtxt))

    print("\n%d of %d rungs lose at least one vertical, %d lose a horizontal"
          % (lost_u, len(out) - 1, lost_v))
    a, b, gone, came = worst
    print("the most movement: k=%d -> %d, %d cells -> %d"
          % (a["k"], b["k"], a["cells"], b["cells"]))
    print("  u lost %s" % " ".join("%.1f" % x for x in gone))
    print("  u gained %s" % " ".join("%.1f" % x for x in came))
    print("%d line changes over %d rungs, for 24 openings added one at a time"
          % (moves, len(out) - 1))
    last = out[-1]
    print("final rung: k=%d, %d cells, %d verticals"
          % (last["k"], last["cells"], len(last["u"]) - 2))
    print("\nnot a proof about the algorithm: each rung is a fresh tessellation.")
    print("What it does show is reach -- one opening at the far end re-places lines")
    print("across the whole plate, so the layout is derived from the whole boundary.")


if __name__ == "__main__":
    main()

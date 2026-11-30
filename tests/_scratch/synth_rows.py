"""Rows of holes, to see whether a single strip still gets cut the short way.

Face 288 is 425 x 73.5 with two rows of twelve holes.  MoI cuts it twelve times
vertically (each cut spans the 73.5 short side) and only four times
horizontally, and the horizontal ones all arrive after the face has been split
into narrow strips.  If the rule is "cut the short way", then a strip that is
narrower than the plate is tall must be cut horizontally -- and a single-row
plate is the cleanest place to see whether that happens.

    python tests/_scratch/synth_rows.py row 6
    python tests/_scratch/synth_rows.py grid 6 2
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import synth_probe as sp  # noqa: E402

HOLE_W, HOLE_H = 15.0, 15.8
PITCH = 40.0


def show(name, holes, pw, pd):
    b = sp.run(holes, quiet=True, pw=pw, pd=pd)
    us = sorted({round(x[0], 1) for x in b} | {round(x[1], 1) for x in b})
    vs = sorted({round(x[2], 1) for x in b} | {round(x[3], 1) for x in b})
    cu = [u for u in us if 0.4 < u < pw - 0.4]
    cv = [v for v in vs if 0.4 < v < pd - 0.4]
    print("%-28s plate %gx%g -> %2d cells   u cuts %-3d %s   v cuts %-3d %s"
          % (name, pw, pd, len(b), len(cu), [round(u, 1) for u in cu],
             len(cv), [round(v, 1) for v in cv]))
    return b


def row(n, pw=240.0, pd=73.5):
    holes = [(PITCH * (i + 0.5) + 20.0, pd / 2.0, HOLE_W, HOLE_H) for i in range(n)]
    show("one row of %d" % n, holes, pw, pd)


def grid(nc, nr, pw=240.0, pd=73.5):
    holes = []
    for j in range(nr):
        cz = pd * (j + 1) / (nr + 1)
        for i in range(nc):
            holes.append((PITCH * (i + 0.5) + 20.0, cz, HOLE_W, HOLE_H))
    show("%dx%d grid" % (nc, nr), holes, pw, pd)


def offset(nc, shift=20.0, base=20.0, pw=240.0, pd=73.5):
    """Two rows, the lower one slid sideways -- the arrangement on face 288."""
    holes = []
    for i in range(nc):
        holes.append((PITCH * (i + 0.5) + base, pd / 3.0, HOLE_W, HOLE_H))
        holes.append((PITCH * (i + 0.5) + base + shift, 2.0 * pd / 3.0, HOLE_W, HOLE_H))
    show("offset rows %d shift %g base %g" % (nc, shift, base), holes, pw, pd)


def order_test(nc=4, shift=5.5, pw=240.0, pd=73.5):
    """Same part, holes cut in a different sequence: does MoI notice?"""
    up = [(PITCH * (i + 0.5) + 20.0, pd / 3.0, HOLE_W, HOLE_H) for i in range(nc)]
    lo = [(PITCH * (i + 0.5) + 20.0 + shift, 2.0 * pd / 3.0, HOLE_W, HOLE_H)
          for i in range(nc)]
    for tag, holes in (("upper then lower", up + lo),
                       ("lower then upper", lo + up),
                       ("interleaved", [h for pair in zip(up, lo) for h in pair]),
                       ("reversed", list(reversed(up + lo)))):
        show(tag, holes, pw, pd)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    mode = sys.argv[1]
    if mode == "row":
        row(int(sys.argv[2]) if len(sys.argv) > 2 else 6)
    elif mode == "grid":
        grid(int(sys.argv[2]), int(sys.argv[3]))
    elif mode == "order":
        order_test(int(sys.argv[2]) if len(sys.argv) > 2 else 4,
                   float(sys.argv[3]) if len(sys.argv) > 3 else 5.5)
    elif mode == "offset":
        offset(int(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 20.0,
               float(sys.argv[4]) if len(sys.argv) > 4 else 20.0)
    elif mode == "scan":
        # grow the plate around a fixed pair of holes: when does the cut flip?
        for pw in (60.0, 80.0, 100.0, 120.0, 140.0):
            holes = [(pw * 0.35, 30.0, HOLE_W, HOLE_H), (pw * 0.65, 30.0, HOLE_W, HOLE_H)]
            show("two holes, plate %g" % pw, holes, pw, 60.0)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()

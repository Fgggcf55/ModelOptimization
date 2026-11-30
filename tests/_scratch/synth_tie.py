"""One conflict, nothing else: two holes whose two axes are both valid.

Face 288 spends six cuts choosing between two nearly-equal vertical axes, 5.5
apart, one through an upper-row hole and one through a lower-row one.  Both
cuts pass through both holes, so either one absorbs the pair and the other
disappears -- a straight A-or-B.

A plate with exactly those two holes and no others needs exactly one cut, so
whatever MoI does is that A-or-B with nothing else in the way.  Sweep the offset
between the two holes and the position of the pair and the rule has to show.

    python tests/_scratch/synth_tie.py sweep
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import synth_probe as sp  # noqa: E402

PW, PD = 240.0, 73.5
UP_H, LO_H = 17.2, 11.4          # the two widths on face 288


def probe(cu, cl, wu=UP_H, wl=LO_H, pw=PW, pd=PD, quiet=False):
    holes = [(cu, pd / 3.0, wu, wu * 0.9), (cl, 2.0 * pd / 3.0, wl, wl * 0.9)]
    b = sp.run(holes, quiet=True, pw=pw, pd=pd)
    us = sorted({round(x[0], 1) for x in b} | {round(x[1], 1) for x in b})
    cuts = [u for u in us if 0.4 < u < pw - 0.4]
    pick = "upper" if cuts and abs(cuts[0] - cu) < 0.3 else (
        "lower" if cuts and abs(cuts[0] - cl) < 0.3 else "?")
    if not quiet:
        print("upper u=%6.1f  lower u=%6.1f  offset %+5.1f -> %d cells, cut %s -> %s"
              % (cu, cl, cl - cu, len(b), cuts, pick))
    return pick, cuts


def sweep():
    print("pair centred on u=120, offset from -8 to +8:")
    for d in (-8.0, -6.0, -5.5, -4.0, -2.0, 0.0, 2.0, 4.0, 5.5, 6.0, 8.0):
        probe(120.0 - d / 2.0, 120.0 + d / 2.0)
    print("pair slid along u (offset +5.5):")
    for cu in (30.0, 60.0, 90.0, 120.0, 150.0, 180.0, 210.0):
        probe(cu, cu + 5.5)
    print("pair in a wider plate (offset +5.5, centred):")
    for pw in (120.0, 240.0, 360.0):
        probe(pw / 2.0, pw / 2.0 + 5.5, pw=pw)


def widths():
    print("same two-hole plate, offset +5.5, varying the two hole widths:")
    for wu, wl in ((17.2, 11.4), (11.4, 17.2), (15.0, 15.0), (20.0, 15.0), (15.0, 20.0)):
        probe(120.0, 125.5, wu=wu, wl=wl)
    print("offset -5.5 (upper to the right this time):")
    for wu, wl in ((17.2, 11.4), (11.4, 17.2), (15.0, 15.0)):
        probe(122.8, 117.2, wu=wu, wl=wl)
    print("equal widths 15, offset sweeps, upper to the left:")
    for d in (3.0, 5.5, 7.0):
        probe(120.0, 120.0 + d, wu=15.0, wl=15.0)


def one_row(cu, cl, wu, wl, pd=60.0):
    holes = [(cu, pd / 2.0, wu, wu * 0.9), (cl, pd / 2.0, wl, wl * 0.9)]
    b = sp.run(holes, quiet=True, pw=PW, pd=pd)
    us = sorted({round(x[0], 1) for x in b} | {round(x[1], 1) for x in b})
    cuts = [u for u in us if 0.4 < u < PW - 0.4]
    print("same row: u=%6.1f(w%4.1f) / u=%6.1f(w%4.1f) -> %d cells, cuts %s"
          % (cu, wu, cl, wl, len(b), cuts))


def tests():
    print("two holes side by side, same row, plate 240x60:")
    for wu, wl in ((17.2, 11.4), (11.4, 17.2), (15.0, 15.0)):
        one_row(120.0, 125.5, wu, wl)
    print("mirror the pair inside the plate (offset +5.5 -> pair near u=114.5):")
    probe(240.0 - 125.5, 240.0 - 120.0)     # upper at 114.5, lower at 120
    print("mirror the whole part: same pair reflected, upper row stays upper")
    probe(240.0 - 125.5, 240.0 - 120.0, wu=UP_H, wl=LO_H)


def mirror():
    """A pair far from the centre and the same pair reflected: is the answer
    reflected too, or is it always the larger u?"""
    print("left pair, upper 40 lower 45.5:")
    probe(40.0, 45.5)
    print("its mirror, upper 200 lower 194.5 (a reflected answer would be 194.5):")
    probe(200.0, 194.5)
    print("local copy at a different place, upper 40 lower 34.5 (larger u = 40):")
    probe(40.0, 34.5)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    if sys.argv[1] == "mirror":
        mirror()
    elif sys.argv[1] == "tests":
        tests()
    elif sys.argv[1] == "widths":
        widths()
    elif sys.argv[1] == "sweep":
        sweep()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()

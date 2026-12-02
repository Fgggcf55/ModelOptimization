"""Section 81: is "used" a *state* -- intact at arrival -- rather than a shape?

§80 killed the static predicates: how many of a band's openings a perpendicular
cut crosses, how many it misses, and how far off centre it passes all fail to
separate the 11 centres the reference uses from the 7 it does not.  The one
opening left was *when*: a band may be "used" exactly when no perpendicular cut
has reached it yet at the moment its own line arrives (§80.6).

This replays each face's reference order and records, for every candidate band,
the state just before its own line:

  idx     where its line sits in the order (the product's `plan` for 288/155,
          42's window order from §75)
  prior   perpendicular cuts that arrive *before* it and pass strictly inside
          one of the band's openings (ring split)
  after   the same, arriving later
  crossed prior + after, i.e. §80's static number

Prediction to test: used <=> prior == 0.

Arrival index of an unused band (its line never arrives) is taken as the end of
the row phase, which is the latest it could possibly be; the count is then the
largest it can get, so the test is generous to the hypothesis.

    ./runtime/python.exe tests/_scratch/state_pred.py [rows|cols]
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import orders42 as O42  # noqa: E402
from forgebridge import paving  # noqa: E402

TOL = 0.12


def bands(ops, axis):
    key = (lambda o: (round(o["v0"], 2), round(o["v1"], 2))) if axis == "H" \
        else (lambda o: (round(o["u0"], 2), round(o["u1"], 2)))
    out = {}
    for o in ops:
        out.setdefault(key(o), []).append(o)
    rows = [(lo, hi, 0.5 * (lo + hi), os_) for (lo, hi), os_ in out.items()]
    return sorted(rows, key=lambda t: t[2])


def sequence(face, cols, rows_):
    """The face's reference order as [(position, axis)]."""
    if face == 42:
        return [(p, a) for p, a, _, _, _ in O42.seq_window()]
    return [(p, a) for p, a, _ in paving.plan(rows_, cols)]


def hits(os_, position, cut):
    """Does a ``cut``-axis line at ``position`` split any of these openings?

    The axis is the *line's*, not the band's: a row's perpendicular is a
    vertical, and a vertical is measured on the openings' u extent.
    """
    for o in os_:
        a0, a1 = (o["u0"], o["u1"]) if cut == "V" else (o["v0"], o["v1"])
        if a0 + 1e-6 < position < a1 - 1e-6:
            return True
    return False


def measure(face, axis):
    region, cells, cols, rows_ = CR.reference(face)
    ops = paving.openings(region)
    want = rows_ if axis == "H" else cols
    perp = "V" if axis == "H" else "H"
    seq = sequence(face, cols, rows_)
    last = len(seq)

    recs = []
    for lo, hi, centre, os_ in bands(ops, axis):
        used = any(abs(centre - w) < TOL for w in want)
        idx = None
        for k, (p, a) in enumerate(seq):
            if a == axis and abs(p - centre) < TOL:
                idx = k
                break
        guess = idx is None
        if guess:
            idx = last                      # never arrives: latest possible
        prior = [p for k, (p, a) in enumerate(seq)
                 if a == perp and k < idx and hits(os_, p, perp)]
        after = [p for k, (p, a) in enumerate(seq)
                 if a == perp and k >= idx and hits(os_, p, perp)]
        recs.append(dict(face=face, lo=lo, hi=hi, centre=centre, used=used,
                         idx=idx, guess=guess, n=len(os_),
                         prior=len(prior), after=len(after),
                         crossed=len(prior) + len(after),
                         where=" ".join("%.2f" % x for x in prior)))
    return recs


def table(recs, axis):
    print("%-4s %7s-%-7s %7s %-4s %4s %6s %6s %8s %s"
          % ("face", "lo", "hi", "centre", "use", "idx", "prior", "after", "crossed", "prior at"))
    for r in recs:
        print("%-4d %7.2f-%-7.2f %7.2f %-4s %4d %6d %6d %8d %s"
              % (r["face"], r["lo"], r["hi"], r["centre"],
                 "YES" if r["used"] else "-", r["idx"], r["prior"], r["after"],
                 r["crossed"], r["where"]))


def judge(recs):
    ok = 0
    for r in recs:
        pred = r["prior"] == 0
        good = pred == r["used"]
        ok += good
        if not good:
            print("  MISS %-4d centre %7.2f used=%-3s prior=%d  %s"
                  % (r["face"], r["centre"], r["used"], r["prior"], r["where"]))
    print("  %d of %d bands agree with 'used <=> prior == 0' (trivial all-used %d)"
          % (ok, len(recs), sum(1 for r in recs if r["used"])))


def main():
    axis = "V" if (len(sys.argv) > 1 and sys.argv[1] == "cols") else "H"
    print("=== %s bands: state at arrival ==="
          % ("row" if axis == "H" else "column"))
    recs = []
    for face in (288, 42, 155):
        recs += measure(face, axis)
    table(recs, axis)
    print()
    judge(recs)
    print("\nstatic vs state (rows of each face):")
    for face in (288, 42, 155):
        sub = [r for r in recs if r["face"] == face]
        same = sum(1 for r in sub if r["prior"] == r["crossed"])
        print("  %-4d %d of %d bands: prior == crossed"
              % (face, same, len(sub)))


if __name__ == "__main__":
    main()

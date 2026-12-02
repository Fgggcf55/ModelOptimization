"""Which rows disagree about the count across a face, and by how much.

    python tests/_scratch/axis_pool.py [def]

``_axis_count`` reads three rows of a face and takes the median of their counts.
That drops a bound row that alone is over the angle limit -- on Hull4's face 23
the u = 0 row turns 33 deg along v while the midline and the far side turn under
12, so the band is one cell across and the chord sags 31.6 mm (§101.1).

This probe does not change anything: it runs ``_grid_counts`` with
``FB_DEBUG_AXIS`` on, parses the three picks per (face, axis), and prints what
the median and the max of them would be.  Faces where they differ are exactly
the faces a "larger row wins" rule would touch.
"""
import os
import re
import subprocess
import sys

SPAN = re.compile(r"face=(\d+) axis=(\d) frac=([\d.]+) -> (\d+)\s+\(row (\d+), local (\d+)\)")


def main():
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 9
    env = dict(os.environ, FB_DEBUG_AXIS="1")
    out = subprocess.run(
        [sys.executable, "tests/_scratch/expand23.py", str(ident), "23", "1"],
        env=env, capture_output=True, text=True,
    ).stderr
    seen = {}
    for line in out.splitlines():
        hit = SPAN.search(line)
        if not hit:
            continue
        face, axis, frac = int(hit.group(1)), int(hit.group(2)), float(hit.group(3))
        seen.setdefault((face, axis), {})[frac] = (int(hit.group(4)), int(hit.group(5)), int(hit.group(6)))
    print("%4s %4s  %-18s %6s %6s %6s" % ("face", "axis", "picks", "median", "max", "delta"))
    moved = 0
    for (face, axis), rows in sorted(seen.items()):
        picks = [rows[f][0] for f in sorted(rows)]
        med = int(round(float(sorted(picks)[len(picks) // 2])))
        top = max(picks)
        if top != med:
            moved += 1
        print("%4d %4d  %-18s %6d %6d %6d%s"
              % (face + 1, axis, str(picks), med, top, top - med, "  <--" if top != med else ""))
    print("\n%d of %d (face, axis) pairs would move" % (moved, len(seen)))


if __name__ == "__main__":
    main()

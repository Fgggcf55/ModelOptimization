"""The size guard must count the polygons a CAD run list produces, not its input.

A 14 M-triangle part was refused because ``build_topology`` charged the source
triangle count as the output count.  For a recorded CAD layout the cell list is
the real output and the triangles are consumed one run at a time, so the guard
must use those numbers.  This builds a two-by-two grid (8 triangles, 4 cells) and
sets the face limit between the two figures: the old rule refused, the new one
must accept.

    python tests/_scratch/guard_test.py
"""
import os
import sys

sys.path.insert(0, "app")

import numpy as np  # noqa: E402

from forgebridge.topology import TopologyError, build_topology  # noqa: E402


def grid():
    """3x3 points, four unit cells, two CCW triangles each."""
    points = np.array([[x, y, 0.] for y in range(3) for x in range(3)], dtype=np.float64)
    triangles = []
    for j in range(2):
        for i in range(2):
            a = j*3 + i
            b, c, d = a+1, a+4, a+3
            triangles.append([a, b, c])
            triangles.append([a, c, d])
    return points, np.asarray(triangles, dtype=np.int64)


def run_with(runs, **limits):
    points, triangles = grid()
    return build_topology(points, None, triangles, "ngons", cad_runs=runs, **limits)


def main():
    points, triangles = grid()
    print("mesh: %d triangles, %d points" % (len(triangles), len(points)))
    cells = [2, 2, 2, 2]
    runs = [("plane_cells", len(triangles), [[1., 0., 0.], [0., 1., 0.]], cells)]

    ok = True
    try:
        result = run_with(runs, max_output_faces=5)
        print("CAD run, limit 5 faces  -> accepted, %d polygons (cells %s)"
              % (len(result.polygons), cells))
    except TopologyError as exc:
        ok = False
        print("CAD run, limit 5 faces  -> REJECTED (wrong): %s" % exc)

    try:
        run_with(None, max_output_faces=5)
        ok = False
        print("no run list, limit 5    -> accepted (wrong)")
    except TopologyError as exc:
        print("no run list, limit 5    -> rejected as before: %s" % str(exc)[:60])

    os.environ["FORGEBRIDGE_MAX_FACES"] = "3"
    try:
        run_with(runs)
        ok = False
        print("env limit 3 faces       -> accepted (wrong)")
    except TopologyError as exc:
        print("env limit 3 faces       -> rejected via environment: %s" % str(exc)[:60])
    del os.environ["FORGEBRIDGE_MAX_FACES"]

    os.environ["FORGEBRIDGE_MAX_WORKING_MB"] = "0"
    try:
        run_with(runs)
        ok = False
        print("env working 0 MB        -> accepted (wrong)")
    except TopologyError as exc:
        print("env working 0 MB        -> rejected via environment: %s" % str(exc)[:60])
    del os.environ["FORGEBRIDGE_MAX_WORKING_MB"]

    print("RESULT", "ok" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

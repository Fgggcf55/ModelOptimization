"""T17 - 一个矩形里多个孔洞、孔边降点，以及扇区之间不许多余对角线。

T16 只需保证"一个孔被四个角包住"。这一套管三件新规矩：

  * 一个矩形里放下多个孔时，孔与孔之间自动拉一条中线，把矩形切成若干格，
    每个孔连自己那一格的四个角；
  * 孔边先塌稀再连（60 个点连到四个角就是一张蜘蛛网），塌稀不许弄破模型；
  * 扇区之间用三角形过渡，不再生成要切对角线的四边形——那条对角线就是
    之前那条从角穿过孔的长线。
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb

sys.path.insert(0, str(fb.APP / "app"))

import numpy as np  # noqa: E402

from forgebridge import mesh_edit  # noqa: E402

S = fb.Suite("t17", "多孔洞中线、孔边降点与扇区过渡")

CELL = 0.01
COUNT = 8


def grid_part(holes):
    xs = np.linspace(0, CELL * COUNT, COUNT + 1)
    grid = np.array([[x, y, 0.] for y in xs for x in xs])
    faces = []
    for row in range(COUNT):
        for col in range(COUNT):
            if (row, col) in holes:
                continue
            a = row * (COUNT + 1) + col
            b, c, d = a + 1, a + COUNT + 2, a + COUNT + 1
            faces.append((a, b, c))
            faces.append((a, c, d))
    return grid, np.asarray(faces, dtype=np.int64)


def slab(holes, depth=0.004):
    """The same grid, closed off with a floor and a ring of side walls.

    A bare sheet is open along its own outline, so "no open edges" could never
    hold however good the patch was. Closing it makes the check mean what it
    says: the patch is watertight *and* it did not tear the part.
    """
    top, faces = grid_part(holes)
    n = len(top)
    bottom = top.copy()
    bottom[:, 2] = -depth
    pos = np.concatenate((top, bottom))
    walls = []
    for a, b in mesh_edit._subset_border(faces):
        a, b = int(a), int(b)
        walls.append((a, b, b + n))
        walls.append((a, b + n, a + n))
    tri = np.concatenate((faces, faces[:, ::-1] + n,
                          np.asarray(walls, dtype=np.int64).reshape(-1, 3)))
    return pos, tri


def washer(segments=36, radius=0.04, side=0.2, depth=0.005):
    """A square plate with a many-sided hole: closed, and dense on the rim."""
    angles = np.linspace(0, 2 * math.pi, segments, endpoint=False)
    ring = np.stack((np.cos(angles) * radius, np.sin(angles) * radius, np.zeros(segments)), axis=1)
    bottom = ring.copy()
    bottom[:, 2] = -depth
    half = side / 2.
    square_top = np.array([[-half, -half, 0.], [half, -half, 0.],
                           [half, half, 0.], [-half, half, 0.]])
    square_bottom = square_top.copy()
    square_bottom[:, 2] = -depth
    pos = np.concatenate((ring, bottom, square_top, square_bottom))
    uv = pos[:, :2]
    rim = list(range(segments))
    edge = [2 * segments + i for i in range(4)]
    # the caps reuse the shipped four-corner fan, so the fixture is closed by
    # construction rather than by a second triangulator that could disagree
    cap, _ = mesh_edit._corner_fan(rim, edge, uv)
    index = {}
    for i in range(segments):
        index[i] = segments + i
    for i in range(4):
        index[2 * segments + i] = 2 * segments + 4 + i
    faces = list(cap)
    for a, b, c in cap:
        faces.append((index[a], index[c], index[b]))
    for c in range(4):
        d = (c + 1) % 4
        faces.append((2 * segments + c, 2 * segments + 4 + c, 2 * segments + 4 + d))
        faces.append((2 * segments + c, 2 * segments + 4 + d, 2 * segments + d))
    for a in range(segments):
        b = (a + 1) % segments
        faces.append((a, segments + a, segments + b))
        faces.append((a, segments + b, b))
    return pos, np.asarray([f for f in faces if len(set(f)) == 3], dtype=np.int64)


def corners_of(pos, half):
    hub = pos[:, :2]
    found = np.flatnonzero((np.abs(np.abs(hub[:, 0]) - half) < 1e-9)
                           & (np.abs(np.abs(hub[:, 1]) - half) < 1e-9))
    return {int(v) for v in found}


def adjacency(faces):
    near = {}
    for a, b, c in faces:
        for i, j in ((a, b), (b, c), (c, a)):
            near.setdefault(int(i), set()).add(int(j))
            near.setdefault(int(j), set()).add(int(i))
    return near


def on_the_line(out, faces, axis, at, lo, hi):
    """Top-face edges lying on one axis-parallel line, clipped to [lo, hi].

    Counting every edge on that coordinate would also pick up the floor, which
    the patch never touches, and the stub of original grid left outside the cut
    box. Both would make a span check meaningless.
    """
    other = 1 - axis
    edges = {}
    for a, b, c in faces:
        for i, j in ((a, b), (b, c), (c, a)):
            key = (int(min(i, j)), int(max(i, j)))
            edges[key] = edges.get(key, 0) + 1
    found = []
    for (a, b), used in edges.items():
        pa, pb = out[a], out[b]
        if abs(pa[2]) > 1e-9 or abs(pb[2]) > 1e-9:
            continue                      # the floor, not the patched surface
        if abs(pa[axis] - pb[axis]) > 1e-9 or abs(pa[axis] - at) > 1e-6:
            continue
        if min(pa[other], pb[other]) < lo - 1e-6 or max(pa[other], pb[other]) > hi + 1e-6:
            continue                      # the stub outside the rectangle
        found.append((used, abs(pa[other] - pb[other])))
    return found


def split_checks():
    holes = [(2, 2), (5, 5)]
    pos, tri = slab(holes)
    S.eq("two.closed_before", int(mesh_edit._boundary(tri)[0]), 0)
    half = 0.030
    spec = {"origin": [0.045, 0.045, 0.0], "normal": [0, 0, 1], "u": [1, 0, 0],
            "half": [half, half], "thickness": 1e-4}
    out, faces, report = mesh_edit.rect_patch(pos, tri, spec)
    S.eq("two.holes", report["holes"], 2)
    S.eq("two.cells", report["rectangles"], 2)
    S.eq("two.four_corners", report["rect_vertices"], 4)
    S.eq("two.open_edges", int(mesh_edit._boundary(faces)[0]), 0)
    S.eq("two.nonmanifold", int(mesh_edit._boundary(faces)[1]), 0)
    S.eq("two.ring_is_fans_plus_sides", report["inner_faces"],
         sum(report["rim_points"]) + 4 * report["rectangles"])

    # The middle line is drawn halfway between the two holes (x = 40 mm), it
    # runs the whole height of the rectangle, and both cells use it: one edge,
    # two faces. It is the line the artist asked for.
    middle = on_the_line(out, faces, 0, .04, .045 - half, .045 + half)
    S.check("two.middle_line", bool(middle), len(middle))
    if middle:
        span = sum(s for _, s in middle)
        S.check("two.middle_line_spans_the_rect", abs(span - 2 * half) < 2e-3, span)
        S.check("two.middle_line_shared", all(u == 2 for u, _ in middle),
                [u for u, _ in middle])

    for centre in ((.025, .025), (.055, .055)):
        inside = ((np.abs(out[faces][:, :, 0] - centre[0]) < .004).all(axis=1)
                  & (np.abs(out[faces][:, :, 1] - centre[1]) < .004).all(axis=1))
        S.check(f"two.hole_open_{int(centre[0] * 1000)}", not inside.any(), int(inside.sum()))

    four = [(1, 1), (6, 1), (1, 6), (6, 6)]
    pos4, tri4 = slab(four)
    S.eq("four.closed_before", int(mesh_edit._boundary(tri4)[0]), 0)
    out4, faces4, report4 = mesh_edit.rect_patch(
        pos4, tri4, {"origin": [.04, .04, 0], "normal": [0, 0, 1], "u": [1, 0, 0],
                     "half": [.033, .033], "thickness": 1e-4})
    S.eq("four.holes", report4["holes"], 4)
    S.eq("four.cells", report4["rectangles"], 4)
    S.eq("four.open_edges", int(mesh_edit._boundary(faces4)[0]), 0)
    S.eq("four.nonmanifold", int(mesh_edit._boundary(faces4)[1]), 0)
    S.eq("four.ring_is_fans_plus_sides", report4["inner_faces"],
         sum(report4["rim_points"]) + 4 * report4["rectangles"])

    # four holes make a cross: one middle line each way, each spanning the
    # rectangle and each used by the two cells it separates
    for axis, label in ((0, "vertical"), (1, "horizontal")):
        line = on_the_line(out4, faces4, axis, .04, .04 - .033, .04 + .033)
        span = sum(s for _, s in line)
        S.check(f"four.middle_{label}", bool(line), len(line))
        S.check(f"four.middle_{label}_spans_the_rect", abs(span - 2 * .033) < 2e-3, span)
        S.check(f"four.middle_{label}_shared", all(u == 2 for u, _ in line),
                [u for u, _ in line])
    S.note("two", {"inner": report["inner_faces"], "outer": report["outer_faces"],
                   "rim": report["rim_points"], "cells": report["rectangles"]})
    S.note("four", {"inner": report4["inner_faces"], "outer": report4["outer_faces"],
                    "rim": report4["rim_points"], "cells": report4["rectangles"]})


def thin_checks():
    pos, tri = washer()
    S.eq("washer.closed_before", int(mesh_edit._boundary(tri)[0]), 0)
    # the cut box is grown by a collar of 12% before it is cut, so it has to
    # stay inside the plate: 0.08 + 0.0096 < 0.10
    half = 0.08
    spec = {"origin": [0.0, 0.0, 0.0], "normal": [0, 0, 1], "u": [1, 0, 0],
            "half": [half, half], "thickness": 1e-4}
    out, faces, report = mesh_edit.rect_patch(pos, tri, spec)
    S.eq("thin.holes", report["holes"], 1)
    S.eq("thin.rim_before", report["rim_points_before"], 36)
    S.check("thin.rim_reduced", report["hole_vertices"] < 36, report["hole_vertices"])
    S.check("thin.rim_is_a_handful", 4 <= report["hole_vertices"] <= 24, report["hole_vertices"])
    S.eq("thin.ring_is_fans_plus_sides", report["inner_faces"], sum(report["rim_points"]) + 4)
    S.eq("thin.open_edges", int(mesh_edit._boundary(faces)[0]), 0)
    S.eq("thin.nonmanifold", int(mesh_edit._boundary(faces)[1]), 0)

    hub = out[:, :2]
    radius = np.hypot(hub[:, 0], hub[:, 1])
    rim = np.flatnonzero(np.abs(radius - 0.04) < 2e-3)
    S.check("thin.rim_on_the_circle", len(rim) >= 4, int(len(rim)))
    S.eq("thin.no_face_in_the_hole", int((radius < 0.02).sum()), 0)

    inner = report["inner_faces"]
    patch = faces[len(faces) - report["patch_faces"]:][:inner]
    corners = corners_of(out, half)
    touching = sum(1 for t in patch if corners & {int(v) for v in t})
    S.eq("thin.every_triangle_reaches_a_corner", touching, len(patch))

    near = adjacency(faces)
    worst = max([len(near.get(int(v), set()) & corners) for v in rim.tolist()] or [0])
    S.check("thin.no_third_corner", worst <= 2, worst)
    S.note("thin", {"rim": report["rim_points"], "inner": report["inner_faces"],
                    "outer": report["outer_faces"], "holes": report["holes"]})


def main():
    split_checks()
    thin_checks()
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

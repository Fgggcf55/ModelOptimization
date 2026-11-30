"""Score every candidate against the neighbours it has in the FACE's edge array.

Until now an edge has been scored against its geometric neighbours inside its own
loop.  But the score in tessellate2.c is a lookup into the face's edge array --
`penalty[id]`, `cost[id]`, and the two entries either side of `id`.  If those two
entries are array neighbours rather than loop neighbours, then at a loop seam the
neighbour is the last/first edge of a completely different bound, and the score
of a hole's edge depends on where the hole sits in the file.

That would explain the two things nothing else explains: the first cut on face
288 lands on u=382, which is the first FACE_BOUND in the STEP file, and a hole
160 mm away can flip a tie (it changes which array entry is the neighbour).

This prints the cheapest edges under three neighbour conventions:
  loop   -- neighbours inside the same loop (what we have been doing)
  flat   -- neighbours in one array built from the file's bound order
  flat+  -- same, but the outer bound is put last, as the file writes it
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np

import arc_recursion as ar
import step_bounds as sb

P04 = "D:/moi_capture/p04.stp"


def bound_centres(path=P04, want=25):
    """(cx, cz) of every bound of the paved face, in file order."""
    blocks = sb.parse(path)
    faces = []
    for pid, (kind, body) in blocks.items():
        if kind not in ("FACE", "ADVANCED_FACE"):
            continue
        bounds = [r for r in sb.refs(body)
                  if blocks.get(r, ("",))[0] in ("FACE_BOUND", "FACE_OUTER_BOUND")]
        faces.append((len(bounds), pid, bounds))
    faces.sort(reverse=True)
    if want is None:
        count, pid, bounds = faces[0]
    else:
        count, pid, bounds = next(f for f in faces if f[0] == want)
    out = []
    for bid in bounds:
        kind, body = blocks[bid]
        pts = np.array(sb.loop_points(blocks, sb.refs(body)[0]))
        out.append((0.5 * (pts[:, 0].min() + pts[:, 0].max()),
                    0.5 * (pts[:, 2].min() + pts[:, 2].max()),
                    kind == "FACE_OUTER_BOUND"))
    return out, pid


def order_rings(rings, centres):
    """Rings[1:] reordered by which bound they sit on.  Outer stays first.

    The STEP file and the face's uv frame differ by an offset, and the holes'
    u values are all distinct, so the two lists are matched by rank instead of
    by distance: the k-th hole from the left is the k-th bound from the left.
    """
    holes = rings[1:]
    cu = sorted(range(len(holes)),
                key=lambda i: 0.5 * (holes[i]["pts"][:, 0].min()
                                     + holes[i]["pts"][:, 0].max()))
    bounds = [k for k, b in enumerate(centres) if not b[2]]
    bx = sorted(bounds, key=lambda k: centres[k][0])
    rank = {hole_i: file_i for hole_i, file_i in zip(cu, bx)}
    order = sorted(range(len(holes)), key=lambda i: rank[i])
    return [rings[0]] + [holes[i] for i in order]


def opening_order(rings, centres):
    """The u of each opening, in the order the file writes its bound."""
    holes = rings[1:]
    cu = [0.5 * (r["pts"][:, 0].min() + r["pts"][:, 0].max()) for r in holes]
    bounds = [k for k, b in enumerate(centres) if not b[2]]
    by_x = sorted(range(len(cu)), key=lambda i: cu[i])
    file_of = dict(zip(by_x, sorted(bounds, key=lambda k: centres[k][0])))
    return [(file_of[i], cu[i]) for i in range(len(cu))]


def flat_runs(rings, outer_last=False):
    """Every run of every ring, in one array, tagged with its ring index."""
    seq = []
    order = list(range(len(rings)))
    if outer_last:
        order = order[1:] + [0]
    for ri in order:
        for i, j, e, span, cut in ar.runs(rings[ri]):
            seq.append((ri, e, span, cut))
    return seq


def score(seq, wrap=True):
    n = len(seq)
    out = []
    for k, (ri, e, span, cut) in enumerate(seq):
        if not cut or not e.get("line", False):
            continue
        prev = seq[(k - 1) % n] if (wrap or k) else None
        nxt = seq[(k + 1) % n] if (wrap or k + 1 < n) else None
        if prev is None or nxt is None:
            continue
        mean = (prev[2] + span + nxt[2]) / 3.0
        out.append((mean * ar.SCALE, ri, e))
    return out


def show(tag, rows, limit=8):
    rows = sorted(rows, key=lambda r: r[0])
    print("%-6s cheapest: %s" % (tag, ", ".join(
        "%.0f@u%.1f" % (c, float(e["mid"][0])) for c, ri, e in rows[:limit])))


def main():
    centres, pid = bound_centres()
    print("face #%d, %d bounds, file order of the bound centres:" % (pid, len(centres)))
    print("  " + ", ".join("%.1f" % c[0] for c in centres))

    rings = ar.load(288)
    rings = order_rings(rings, centres)
    print("rings: %d, first three openings at u %s"
          % (len(rings), [round(float(r["pts"][:, 0].min()), 1) for r in rings[1:4]]))

    loop_rows = [(r[0], r[1], r[4]) for r in ar.candidates(rings)]
    show("loop", loop_rows)

    for outer_last in (False, True):
        seq = flat_runs(rings, outer_last)
        show("flat+" if outer_last else "flat", score(seq))

    # where does the slot at u=382 score under each convention?
    for tag, rows in (("loop", loop_rows), ("flat", score(flat_runs(rings))),
                      ("flat+", score(flat_runs(rings, True)))):
        rows = sorted(rows, key=lambda r: r[0])
        for pos, (c, ri, e) in enumerate(rows):
            if abs(float(e["mid"][0]) - 382.0) < 2.5:
                print("  %-5s 382 ranks %d of %d, cost %.0f" % (tag, pos + 1, len(rows), c))
                break
        else:
            print("  %-5s 382 not among the line candidates" % tag)


if __name__ == "__main__":
    main()

"""The order the bounds of the paved face appear in the STEP file.

MoI reads the STEP file directly, so its face edge list should follow the file's
FACE_OUTER_BOUND / FACE_BOUND order, which is not the order OCC hands us.  Print
the bounds of the face that carries the most holes, in file order, with each
loop's box, and say whether the order alone would pick MoI's axis.
"""
import re
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")


def parse(path):
    text = open(path, encoding="utf-8", errors="ignore").read()
    blocks = {}
    for m in re.finditer(r"#(\d+)\s*=\s*([A-Z_0-9]+)\s*\((.*?)\)\s*;", text, re.S):
        blocks[int(m.group(1))] = (m.group(2), m.group(3))
    return blocks


def refs(body):
    return [int(x) for x in re.findall(r"#(\d+)", body)]


def numbers(body):
    body = re.sub(r"#\d+", "", body)
    return [float(x) for x in re.findall(r"-?\d+\.?\d*(?:[eE][-+]?\d+)?", body)]


def point(blocks, pid):
    kind, body = blocks[pid]
    if kind == "VERTEX_POINT":
        return point(blocks, refs(body)[0])
    if kind != "CARTESIAN_POINT":
        raise KeyError(kind)
    v = numbers(body)
    return np.array(v[-3:])


def loop_points(blocks, lid, depth=0):
    kind, body = blocks[lid]
    if kind == "VERTEX_POINT":
        return [point(blocks, pid)]
    if kind == "EDGE_CURVE":
        return [point(blocks, refs(body)[0]), point(blocks, refs(body)[1])]
    if kind == "ORIENTED_EDGE":
        r = refs(body)
        return loop_points(blocks, r[-1], depth + 1) if r else []
    if kind == "EDGE_LOOP":
        out = []
        for r in refs(body):
            if r in blocks:
                out.extend(loop_points(blocks, r, depth + 1))
        return out
    return []


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "D:/moi_capture/p04.stp"
    blocks = parse(path)
    faces = []
    for pid, (kind, body) in blocks.items():
        if kind not in ("FACE", "ADVANCED_FACE"):
            continue
        bounds = [r for r in refs(body) if blocks.get(r, ("",))[0] in
                  ("FACE_BOUND", "FACE_OUTER_BOUND")]
        faces.append((len(bounds), pid, bounds))
    faces.sort(reverse=True)
    print("%s: %d faces; bound counts %s"
          % (path.split("/")[-1], len(faces), [f[0] for f in faces[:6]]))
    pick = 0
    for i, f in enumerate(faces[:6]):
        if len(sys.argv) > 2 and f[0] == int(sys.argv[2]):
            pick = i
    faces = [faces[pick]]
    print("face #%d with %d bounds" % (faces[0][1], faces[0][0]))
    want = [float(x) for x in sys.argv[2:]]
    for k, bid in enumerate(faces[0][2]):
        kind, body = blocks[bid]
        lid = refs(body)[0]
        pts = np.array(loop_points(blocks, lid))
        if not len(pts):
            print("  %2d %-16s #%d  (no points)" % (k, kind, bid))
            continue
        print("  %2d %-16s #%d  x %8.2f..%8.2f  z %7.2f..%7.2f  centre %8.2f %7.2f"
              % (k, kind, bid, pts[:, 0].min(), pts[:, 0].max(),
                 pts[:, 2].min(), pts[:, 2].max(),
                 0.5 * (pts[:, 0].min() + pts[:, 0].max()),
                 0.5 * (pts[:, 2].min() + pts[:, 2].max())))


if __name__ == "__main__":
    main()

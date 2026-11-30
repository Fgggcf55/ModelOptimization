"""Which cut came first?  The OBJ lists a cell when it is finished, so the file
order is the order the recursion produced the cells in -- a sequence, not a set.
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import obj_order
import synth_probe as sp


def report(tag, holes, pw=240.0, pd=73.5):
    boxes = sp.run(holes, quiet=True, pw=pw, pd=pd)
    path = sp.OUT_OBJ
    verts, _ = obj_order.read(path)
    levels = sorted({round(float(v), 3) for v in verts[:, 1]})
    print("===== %s  (%d cells, ring read)" % (tag, len(boxes)))
    for lv in levels:
        seq = obj_order.cells_in_order(path, lv)
        if len(seq) != len(boxes):
            continue
        x0 = min(q[0] for q in seq)
        y0 = min(q[2] for q in seq)
        print("  level %s, file order:" % lv)
        for i, q in enumerate(seq):
            print("    %2d  u %7.2f..%7.2f   v %6.2f..%6.2f"
                  % (i, q[0] - x0, q[1] - x0, q[2] - y0, q[3] - y0))
        return
    print("  no level matched")


def main():
    pairs = [(40.0, 45.5), (80.0, 85.5), (120.0, 125.5), (160.0, 165.5)]
    which = sys.argv[1] if len(sys.argv) > 1 else "2"
    idx = {"1": (0,), "2": (1,), "12": (0, 1), "14": (0, 3),
           "23": (1, 2), "all": (0, 1, 2, 3)}.get(which, (0,))
    holes = []
    for i in idx:
        holes.append((pairs[i][0], 24.5, 15.0, 15.8))
        holes.append((pairs[i][0] + 5.5, 49.0, 15.0, 15.8))
    report("pairs " + which, holes)


if __name__ == "__main__":
    main()

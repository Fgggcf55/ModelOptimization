"""List the reference cells of a face (u0 u1 v0 v1 area) plus every distinct
v-edge / u-edge with its count, so the row and column structure can be read
straight off the answer instead of off our own cut list.

    ./runtime/python.exe tests/_scratch/cells42.py 42
    ./runtime/python.exe tests/_scratch/cells42.py 288
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402

TOL = 0.02


def main():
    face = int(sys.argv[1]) if len(sys.argv) > 1 else 42
    region, cells, cols, rows_ = CR.reference(face)
    print("face %d  %d cells" % (face, len(cells)))
    boxes = []
    for p in cells:
        boxes.append((float(p[:, 0].min()), float(p[:, 0].max()),
                      float(p[:, 1].min()), float(p[:, 1].max())))
    boxes.sort(key=lambda b: (round(b[2], 2), round(b[0], 2)))
    for u0, u1, v0, v1 in boxes:
        print("  u %8.2f-%8.2f  v %8.2f-%8.2f   %9.2f" %
              (u0, u1, v0, v1, (u1 - u0) * (v1 - v0)))

    def edges(idx, lo=2):
        vals = []
        for b in boxes:
            vals.extend([b[idx], b[idx + 1]])
        uniq = []
        for x in sorted(vals):
            if uniq and abs(x - uniq[-1][0]) < TOL:
                uniq[-1][1] += 1
                uniq[-1][2].add(round(x, 2))
            else:
                uniq.append([x, 1, {round(x, 2)}])
        print("\n  %s edges (value, count, raw)" % ("u" if idx == 0 else "v"))
        for x, n, raw in uniq:
            if n >= lo:
                print("    %9.2f  x%-3d  %s" % (x, n, sorted(raw)))

    edges(0, 1)
    edges(2, 1)


if __name__ == "__main__":
    main()

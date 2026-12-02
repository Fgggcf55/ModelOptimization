"""The three faces as the product `decompose` leaves them (cells / inside box).

    ./runtime/python.exe tests/_scratch/prod_frames.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import inter42 as I  # noqa: E402
from forgebridge import paving  # noqa: E402


def main():
    for face in (288, 42, 155):
        region, cells, cols, rows_ = CR.reference(face)
        out = paving.decompose(region, cols, rows_)
        print("face %-4d decompose -> %3d cells" % (face, len(out)))
        I.report(out, cells)


if __name__ == "__main__":
    main()

"""Apply the product's surface-distance measurements to an actual ngons FBX."""
import argparse
from pathlib import Path

import numpy as np

from _hull4_triangle_grade import grade
from _r196_trim_grid import faces
from _r200_hull4_compare import read_back
from _r220_strip_score import tessellation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fbx", type=Path)
    path = parser.parse_args().fbx
    triangles_mm, polygons = tessellation(path, read_back(path))
    per, _ = grade(path.stem, triangles_mm, faces)
    worst = np.flatnonzero(np.isclose(per, per.max(), atol=1e-7, rtol=0))
    print("Whole peak FBX polygons (zero-based):", np.unique(polygons[worst]).tolist())


if __name__ == "__main__":
    main()

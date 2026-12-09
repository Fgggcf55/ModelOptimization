"""Apply the product's surface-distance measurements to an actual ngons FBX."""
import argparse
from pathlib import Path

from _hull4_triangle_grade import grade
from _r196_trim_grid import faces
from _r200_hull4_compare import read_back
from _r220_strip_score import tessellation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fbx", type=Path)
    path = parser.parse_args().fbx
    triangles_mm, _ = tessellation(path, read_back(path))
    grade(path.stem, triangles_mm, faces)


if __name__ == "__main__":
    main()

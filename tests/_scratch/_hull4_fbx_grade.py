"""Apply the product's surface-distance measurements to an actual ngons FBX."""
import argparse
import hashlib
from tempfile import NamedTemporaryFile

import OCP
import _hull4_triangle_grade
from pathlib import Path

import numpy as np

from _hull4_triangle_grade import grade
from _r196_trim_grid import faces
from _r200_hull4_compare import DEFINITION, read_back
from _r220_strip_score import tessellation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fbx", type=Path, nargs="+")
    parser.add_argument("--probe-cache", type=Path, help="Optional local cache of exact Hull4 CAD projections")
    args = parser.parse_args()
    cache = args.probe_cache
    previous = None
    if cache is not None:
        digest = hashlib.sha256(DEFINITION.read_bytes())
        for source in (Path(_hull4_triangle_grade.__file__), Path(__file__)):
            digest.update(source.read_bytes())
        digest.update(OCP.__version__.encode())
        previous = {}
        if cache.exists():
            with np.load(cache) as table:
                if str(table["key"]) == digest.hexdigest():
                    previous.update(zip(map(tuple, table["xyz"]), table["distance"], strict=True))
    for path in args.fbx:
        triangles_mm, polygons = tessellation(path, read_back(path))
        per, _ = grade(path.stem, triangles_mm, faces, previous=previous)
        worst = np.flatnonzero(np.isclose(per, per.max(), atol=1e-7, rtol=0))
        print("Whole peak FBX polygons (zero-based):", np.unique(polygons[worst]).tolist())
        if cache is not None:
            with NamedTemporaryFile(dir=cache.parent, delete=False) as tmp:
                np.savez(tmp, key=digest.hexdigest(), xyz=np.asarray(list(previous)), distance=list(previous.values()))
            Path(tmp.name).replace(cache)


if __name__ == "__main__":
    main()

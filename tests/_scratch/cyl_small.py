"""Reproduce the t03 small-feature row on its own and show why the CAD path drops."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

import fblib as fb


def main():
    tag = "cyl-small-probe"
    root, home = fb.fresh_run(tag)
    loaded = fb.stage("load", fb.fixture("cylinder.step"), root / "draft", home=home)
    edit = {"ratio": 1.0, "mode": "ngons", "angle_deg": 12.0,
            "small_mm": 5.0, "rough_deg": 60.0}
    saved = fb.stage(
        "commit", loaded["project"], root / "work.glb", "--work", root / "cache",
        request={"revision": loaded["revision"], "edits": {"0": edit},
                 "output_format": "FBX"},
        request_path=root / "req.json", home=home,
    )
    row = saved["tree"][0]
    for key in ("variant", "triangles", "vertices", "source_triangles",
                "surface_parameters", "cad_fallback"):
        print("%-20s %s" % (key, row.get(key)))
    print("scope", saved.get("scope"))
    return 0


if __name__ == "__main__":
    sys.exit(main())

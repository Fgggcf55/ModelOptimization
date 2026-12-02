"""Hull4 at 12 deg: which faces lost their grid, and where the mesh is open."""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import numpy as np

from forgebridge import cad_source
from forgebridge.simplification import simplify_glb
from forgebridge.surface_settings import surface_settings
import shutil
from pathlib import Path

OUT = Path("tests/_scratch/_out")
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
b = cad_source.baseline(STORE / "9.xbf", OUT / "base9.glb", None, lambda *a, **k: None)
work = OUT / "gap9.glb"
shutil.copyfile(OUT / "base9.glb", work)
rep = simplify_glb(work, 1.0, lambda *a, **k: None, cad_surfaces=b["surfaces"],
                   default_policy=surface_settings(dict(ratio=1.0, mode="ngons", angle_deg=12.0)),
                   reference_span=1.0, cad_wiring=True)
print("keys", sorted(rep.keys()))
for k in ("open_edges", "nonmanifold_edges", "area_source", "area_output"):
    print(k, rep.get(k))
for rec in rep["primitives"]:
    par = rec.get("cad_parameters") or {}
    print("prim %-22s tris %6d angle %s fallback %s"
          % (str(rec.get("name"))[:22], rec.get("triangles", 0),
             par.get("angle_deg"), rec.get("cad_fallback_reason")))

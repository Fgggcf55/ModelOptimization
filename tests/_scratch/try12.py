import sys, traceback
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from forgebridge.surface_settings import surface_settings

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
b = cad_source.baseline(STORE / "9.xbf", Path("tests/_scratch/_out/base9.glb"), None,
                        lambda *a, **k: None)
shape = C._read_cached_shape(b["encoded"]) if b.get("encoded") else None
faces, edges = C._faces(shape, tolerant=True)
try:
    p, t, n, runs, seams, extras = C._build(shape, faces, edges, None, (12.0, 0.0, 35.0), 480000)
    print("built", len(p), len(t))
except Exception as exc:
    print("FAILED:", type(exc).__name__, exc)
    traceback.print_exc(limit=3)

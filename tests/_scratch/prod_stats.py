"""Product-path stats for Hull4 at one angle judgement, for A/B comparison."""
import json, os, shutil, sys
sys.path.insert(0, "tests/_scratch"); sys.path.insert(0, "tests"); sys.path.insert(0, "app")
from pathlib import Path
from forgebridge.cad_source import baseline
from forgebridge.simplification import simplify_glb
from forgebridge.surface_settings import surface_settings

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
OUT = Path("tests/_scratch/_out")
tag = sys.argv[1] if len(sys.argv) > 1 else "ab"
b = baseline(STORE / "9.xbf", OUT / ("ratio_base_%s.glb" % tag), None, lambda *a, **k: None)
work = OUT / ("prod_%s.glb" % tag)
if work.exists():
    work.unlink()
shutil.copyfile(OUT / ("ratio_base_%s.glb" % tag), work)
rep = simplify_glb(work, 1.0, lambda *a, **k: None, cad_surfaces=b["surfaces"],
                   default_policy=surface_settings(dict(ratio=1.0, mode="ngons")),
                   reference_span=1.0, cad_wiring=True)
keys = [k for k in ("output_triangles", "output_vertices", "area_output", "open_edges",
                    "nonmanifold_edges", "target_reached", "target_unreachable", "method") if k in rep]
print("PCT=%s  " % os.environ.get("FB_TURN_PCT", "100") + "  ".join("%s=%s" % (k, rep[k]) for k in keys))

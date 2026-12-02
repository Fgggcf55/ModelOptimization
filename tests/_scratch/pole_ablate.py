"""Ablate the two polar-end rules on a part and report the triangle count.

    python tests/_scratch/pole_ablate.py <def> [none|bound|collapsed|both] [tag]

`bound` disables the "a side a thousandth of its opposite is collapsed" rule,
`collapsed` disables the zero-length-edge rule.  Both were added for Hull4's bow
strips; this says what they cost elsewhere.
"""
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"
OUT = HERE / "_out"

ident = int(sys.argv[1]) if len(sys.argv) > 1 else 11
mode = sys.argv[2] if len(sys.argv) > 2 else "none"
tag = sys.argv[3] if len(sys.argv) > 3 else ("ab_%s" % mode)

from forgebridge import cad_cells as C
from forgebridge.cad_source import baseline
from forgebridge.simplification import simplify_glb
from forgebridge.surface_settings import surface_settings

if mode in ("bound", "both"):
    C._bound_length = lambda *a, **k: 1e9
if mode in ("collapsed", "both"):
    C._collapsed = lambda *a, **k: False

base = OUT / ("ab_base%d.glb" % ident)
b = baseline(STORE / ("%d.xbf" % ident), base, None, lambda *a, **k: None)
work = OUT / (tag + ".glb")
if work.exists():
    work.unlink()
shutil.copyfile(base, work)
t0 = time.perf_counter()
rep = simplify_glb(
    work, 1.0, lambda *a, **k: None,
    cad_surfaces=b["surfaces"],
    default_policy=surface_settings(dict(ratio=1.0, mode="ngons")),
    reference_span=1.0, cad_wiring=True,
)
print("%-10s def %d  tris %6d  verts %6d  area %.3f  %.1fs"
      % (mode, ident, rep["output_triangles"], rep["output_vertices"],
         rep.get("area_output", float("nan")), time.perf_counter() - t0))

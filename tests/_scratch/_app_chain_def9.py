"""Run hull4's definition 9 through the product's own per-part chain.

The CLI can reach the CAD path now (`--ratio` is forwarded as `--retain-ratio`), but
definition 9 only exists inside the capture store.  Writing it out as STEP changed its
face classification (the read-back shape classified 0 grid faces and paved 11,714
triangles instead of 1,448), so this calls the same `cad_source.baseline()` the desktop
uses -- flatten colours, mesh, write GLB, `bind` the analytic surfaces -- and then
`simplify_glb`, the same two steps a part conversion runs.

    FB_STRIP_TRIM=0|1 python tests/_scratch/_app_chain_def9.py [def] [angle] [ratio]
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np

from forgebridge import cad_cells as C, cad_source
from forgebridge.glb import Scene
from forgebridge.simplification import simplify_glb
from forgebridge.surface_settings import surface_settings

IDENT = int(sys.argv[1] if len(sys.argv) > 1 else 9)
ANGLE = float(sys.argv[2] if len(sys.argv) > 2 else 12.0)
RATIO = float(sys.argv[3] if len(sys.argv) > 3 else 0.9)
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")


def emit(*args, **kwargs):
    pass


tmp = Path(tempfile.mkdtemp(prefix="def9-", dir="tests/_scratch"))
part = STORE / ("%d.xbf" % IDENT)
glb = tmp / "part.glb"
started = time.perf_counter()
base = cad_source.baseline(part, glb, None, emit)
print("baseline: %d vertices / %d triangles, %d bound definitions (%.1f s)"
      % (base["vertices"], base["triangles"], len(base["surfaces"]), time.perf_counter() - started))
if not base["surfaces"]:
    raise SystemExit("the part did not bind to its CAD surfaces -- simplify_glb cannot take the CAD path")

policy = surface_settings(dict(angle_deg=ANGLE, small_mm=0.0, rough_deg=35.0))
started = time.perf_counter()
report = simplify_glb(glb, RATIO, emit, cad_surfaces=base["surfaces"], default_policy=policy)
print("simplification: %s  %d -> %d triangles  (%.1f s)"
      % (report["method"], report["source_triangles"], report["output_triangles"],
         time.perf_counter() - started))
for record in report["primitives"]:
    if record.get("cad_parameters"):
        print("cad_parameters: %s" % record["cad_parameters"])
    if record.get("cad_fallback_reason"):
        print("cad_fallback_reason: %s" % record["cad_fallback_reason"])

scene = Scene(glb)
try:
    prim = scene.data["meshes"][0]["primitives"][0]
    out = np.asarray(scene.accessor(prim["attributes"]["POSITION"]), float).copy()
    tri = np.asarray(scene.accessor(prim["indices"]), np.int64).ravel().reshape(-1, 3)
finally:
    scene.close()

# The baseline is what the tessellation replaced; read it before the rewrite.
_, label = cad_source.read_definition(part)
shape = __import__("OCP.XCAFDoc", fromlist=["XCAFDoc_ShapeTool"]).XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)


def gap(surf, pts):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.gp import gp_Pnt
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        if isinstance(surf, BRepAdaptor_Surface):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            out[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
        else:
            out[i] = abs(surf.Distance(gp_Pnt(*p)))
    return out


def wpct(value, weight, q):
    order = np.argsort(value)
    v, c = np.asarray(value)[order], np.cumsum(np.asarray(weight)[order])
    return float(np.interp(q / 100.0 * c[-1], c, v))


def grade(name, points, triangles):
    A = points[triangles] * 1000.0
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    probes = np.concatenate([A.mean(1, keepdims=True),
                             (A + np.roll(A, -1, axis=1)) * 0.5], axis=1).reshape(-1, 3)
    near = np.full(len(probes), np.inf)
    for surf, _b, _r, _l, _s in faces:
        near = np.minimum(near, gap(surf, probes))
    per = near.reshape(len(triangles), 4).max(1)
    print("%-9s tris %5d  area %6.2f m2" % (name, len(per), area.sum() / 1e6))
    print("          p50 %.3f  p90 %.3f  p99 %.3f  max %.3f mm"
          % tuple(np.percentile(per, [50, 90, 99, 100])))
    print("          by area: p50 %.3f  p90 %.3f  p99 %.3f mm"
          % tuple(wpct(per, area, q) for q in (50, 90, 99)))
    for lo in (0.1, 0.5, 1.0, 2.0):
        m = per > lo
        print("          over %.1f mm: %4d tris  %5.1f%% of area"
              % (lo, m.sum(), 100 * area[m].sum() / area.sum()))
    return per, area


# The 12 degree gates, re-based on 2026-12-09 (round 186, decision A: keep MoI's
# wiring).  Gates 3-6 used to be 0.5/0.5/0.5/0.3 x MoI; matching MoI's one-row
# bands on faces 26/28 costs exactly that headroom, so they are now read against
# MoI itself: our mesh may be no coarser than MoI's own (1.0 x).  The MoI numbers
# are the 12 degree oracle's (hull4_moi.obj, 31 faces).
GATES = {
    "tris": 1913,          # 1.25 x MoI's 1,530
    "area": 61.35,         # source area, +-0.5%
    "area_frac": 0.005,
    "p50_area": 6.841,     # 1.0 x MoI
    "p90_area": 29.904,
    "p99_area": 64.028,
    "max": 64.028,
}


def gates(per, area):
    row = [
        ("1 tris", "%d" % len(per), "<= %d" % GATES["tris"],
         len(per) <= GATES["tris"]),
        ("2 area", "%.2f m2" % (area.sum() / 1e6),
         "src %.2f +-0.5%%" % GATES["area"],
         abs(area.sum() / 1e6 - GATES["area"]) <= GATES["area_frac"] * GATES["area"]),
    ]
    for label, q, key in (("3 p50 area", 50, "p50_area"),
                          ("4 p90 area", 90, "p90_area"),
                          ("5 p99 area", 99, "p99_area")):
        value = wpct(per, area, q)
        row.append((label, "%.3f mm" % value, "<= %.3f" % GATES[key],
                    value <= GATES[key]))
    top = float(per.max())
    row.append(("6 max", "%.3f mm" % top, "<= %.3f" % GATES["max"],
                top <= GATES["max"]))
    print("gates (12 deg, decision A):")
    for label, value, limit, ok in row:
        print("  %-10s %-12s %-18s %s" % (label, value, limit, "PASS" if ok else "FAIL"))
    print("  7 outline  not measured here")
    return all(item[3] for item in row)


per, area = grade("result", out, tri)
gates(per, area)


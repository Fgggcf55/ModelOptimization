"""Frozen Hull4 triangle-to-analytic-surface measurements, in CAD millimetres."""
import numpy as np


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


def grade(name, triangles_mm, faces, *, previous=None):
    A = triangles_mm
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    probes = np.concatenate([A.mean(1, keepdims=True),
                             (A + np.roll(A, -1, axis=1)) * 0.5], axis=1).reshape(-1, 3)
    unique, inverse = np.unique(probes, axis=0, return_inverse=True)
    near = np.full(len(unique), np.inf)
    if previous is not None:
        near = np.array([previous.get(tuple(p), np.inf) for p in unique])
    missing = ~np.isfinite(near)
    if missing.any():
        pending = unique[missing]
        minimum = np.full(len(pending), np.inf)
        for surf, _b, _r, _l, _s in faces:
            minimum = np.minimum(minimum, gap(surf, pending))
        near[missing] = minimum
        if previous is not None:
            previous.update(zip(map(tuple, pending), minimum, strict=True))
    if previous is not None:
        print(f"Exact CAD distances reused {len(unique)-missing.sum()} of {len(unique)} probes")
    per = near[inverse].reshape(len(A), 4).max(1)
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

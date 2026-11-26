"""T8 - geometric fidelity measured on the engine triangles, plus polygon-layer checks.

* topology of the exported triangles: closedness, non-manifold edges, Euler
  characteristic against the expected genus of each fixture
* outward winding and volume/area compared with the exact CAD body
* FBX polygon layer: planarity, repeated corners, and holes must stay open
* determinism: two cold runs must produce byte-identical outputs
"""
from __future__ import annotations

import hashlib
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb
import fixtures as fx
from fbx_tools import FBX
from glb_tools import GLB

S = fb.Suite("t08", "几何质量不变量")

GENUS = {"box": 0, "cylinder": 0, "sphere": 0, "cone": 0, "torus": 1,
         "plate_holes": 4, "slot": 0, "shell_box": 0}
OPEN_SHELLS = set()


def cad_stats(shape):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    surf = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, surf)
    return {"volume_mm3": abs(props.Mass()), "area_mm2": surf.Mass()}


def welded_triangles(glb, tol=1e-6):
    """Triangle soup with vertices welded by rounded position."""
    index = {}
    tris = []
    points = []
    for _, _, prim in glb.primitives():
        pos = glb.positions(prim)
        idx = glb.indices(prim)
        if idx is None:
            idx = list(range(len(pos) // 3))
        mapping = []
        for v in idx:
            key = tuple(round(pos[3 * v + a] / tol) for a in range(3))
            if key not in index:
                index[key] = len(points)
                points.append((pos[3 * v], pos[3 * v + 1], pos[3 * v + 2]))
            mapping.append(index[key])
        for k in range(0, len(mapping), 3):
            tris.append(tuple(mapping[k:k + 3]))
    return points, tris


def mesh_stats(points, tris):
    edges = Counter()
    degenerate = 0
    volume = area = 0.0
    for tri in tris:
        a, b, c = (points[i] for i in tri)
        if len({*tri}) < 3:
            degenerate += 1
            continue
        for u, v in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            edges[(min(u, v), max(u, v))] += 1
        volume += (a[0] * (b[1] * c[2] - b[2] * c[1])
                   - a[1] * (b[0] * c[2] - b[2] * c[0])
                   + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
        ux, uy, uz = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        vx, vy, vz = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
        cx, cy, cz = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
        area += 0.5 * (cx * cx + cy * cy + cz * cz) ** 0.5
    return {
        "points": len(points), "triangles": len(tris), "edges": len(edges),
        "boundary": sum(1 for c in edges.values() if c == 1),
        "nonmanifold": sum(1 for c in edges.values() if c > 2),
        "degenerate": degenerate,
        "euler": len(points) - len(edges) + len(tris),
        "volume_m3": volume, "area_m2": area,
    }


def poly_planarity(fbx):
    """Largest corner deviation from the best plane, relative to the polygon size."""
    worst = 0.0
    repeated = 0
    for geo in fbx.geometry():
        verts = geo.first("Vertices").props[0]
        points = [tuple(verts[i:i + 3]) for i in range(0, len(verts), 3)]
        for poly in fbx.polygons(geo)[0]:
            if len(set(poly)) != len(poly):
                repeated += 1
            pts = [points[i] for i in poly]
            n = [0.0, 0.0, 0.0]
            for k in range(len(pts)):
                a, b = pts[k], pts[(k + 1) % len(pts)]
                n[0] += (a[1] - b[1]) * (a[2] + b[2])
                n[1] += (a[2] - b[2]) * (a[0] + b[0])
                n[2] += (a[0] - b[0]) * (a[1] + b[1])
            mag = sum(c * c for c in n) ** 0.5
            if mag < 1e-12:
                continue
            nx, ny, nz = (c / mag for c in n)
            centre = [sum(p[a] for p in pts) / len(pts) for a in range(3)]
            diag = max(
                sum((p[a] - q[a]) ** 2 for a in range(3)) ** 0.5
                for p in pts for q in pts
            )
            if diag < 1e-12:
                continue
            for p in pts:
                d = abs(sum((p[a] - centre[a]) * (nx, ny, nz)[a] for a in range(3)))
                worst = max(worst, d / diag)
    return {"worst_planarity": worst, "repeated_corners": repeated}


def hole_centres_covered(fbx, holes):
    """True if any horizontal polygon covers one of the given hole centres."""
    found = []
    for geo in fbx.geometry():
        verts = geo.first("Vertices").props[0]
        points = [tuple(verts[i:i + 3]) for i in range(0, len(verts), 3)]
        for pi, poly in enumerate(fbx.polygons(geo)[0]):
            pts = [points[i] for i in poly]
            n = [0.0, 0.0, 0.0]
            for k in range(len(pts)):
                a, b = pts[k], pts[(k + 1) % len(pts)]
                n[0] += (a[1] - b[1]) * (a[2] + b[2])
                n[1] += (a[2] - b[2]) * (a[0] + b[0])
                n[2] += (a[0] - b[0]) * (a[1] + b[1])
            mag = sum(c * c for c in n) ** 0.5
            if mag == 0 or abs(n[1] / mag) < 0.95:
                continue
            for px, pz in holes:
                hit = False
                for k in range(len(pts)):
                    x1, z1 = pts[k][0], pts[k][2]
                    x2, z2 = pts[(k + 1) % len(pts)][0], pts[(k + 1) % len(pts)][2]
                    if (z1 > pz) != (z2 > pz):
                        xint = x1 + (pz - z1) * (x2 - x1) / (z2 - z1)
                        if px < xint:
                            hit = not hit
                if hit:
                    found.append((pi, len(poly), px, pz))
    return found


def one(name, tag_suffix=""):
    root, home = fb.fresh_run(f"t08-{name}{tag_suffix}")
    loaded = fb.stage("load", fb.fixture(f"{name}.step"), root / "draft", home=home)
    saved = fb.stage(
        "commit", loaded["project"], root / "work.glb", "--work", root / "cache",
        request={"revision": loaded["revision"],
                 "edits": {"0": {"ratio": 0.10, "mode": "ngons"}},
                 "output_format": "FBX"},
        request_path=root / "req.json", home=home,
    )
    out = fb.stage(
        "export", saved["project"], root / "out.fbx", "--work", root / "cache",
        request={"revision": saved["revision"], "output_format": "FBX"},
        request_path=root / "req.json", home=home,
    )
    key = saved["tree"][0]["variant"]
    part = root / "work.glb.cad" / f"{key}.glb"
    return {"root": root, "saved": saved, "export": out, "part": part,
            "fbx": FBX(root / "out.fbx"),
            "glb": GLB(part) if part.is_file() else GLB(root / "out.fbx")}


def main():
    cases = {
        "box": fx.box, "cylinder": fx.cylinder, "sphere": fx.sphere,
        "cone": fx.cone, "torus": fx.torus, "plate_holes": fx.plate,
        "shell_box": fx.shell, "slot": fx.slot,
    }
    for name, maker in cases.items():
        ctx = one(name)
        cad = cad_stats(maker())
        points, tris = welded_triangles(ctx["glb"])
        stats = mesh_stats(points, tris)
        saved = ctx["saved"]
        vol_ratio = stats["volume_m3"] * 1e9 / max(cad["volume_mm3"], 1e-9)
        area_ratio = stats["area_m2"] * 1e6 / max(cad["area_mm2"], 1e-9)
        print(f"  {name:12s} tri={saved['triangles']:5d} pts={stats['points']:4d} "
              f"euler={stats['euler']:3d} boundary={stats['boundary']:3d} "
              f"vol={vol_ratio:6.3f} area={area_ratio:6.3f}")

        S.eq(f"{name}.no_nonmanifold", stats["nonmanifold"], 0)
        S.eq(f"{name}.no_degenerate", stats["degenerate"], 0)
        S.check(f"{name}.volume_plausible", 0.80 <= vol_ratio <= 1.02,
                f"{vol_ratio:.4f}")
        S.check(f"{name}.area_plausible", 0.80 <= area_ratio <= 1.02,
                f"{area_ratio:.4f}")
        if name in GENUS:
            g = GENUS[name]
            S.eq(f"{name}.watertight", stats["boundary"], 0)
            S.eq(f"{name}.euler_matches_genus", stats["euler"], 2 - 2 * g)
            S.check(f"{name}.outward_winding", stats["volume_m3"] > 0, stats["volume_m3"])
        else:
            S.check(f"{name}.open_shell_has_boundary", stats["boundary"] > 0,
                    stats["boundary"])

        planarity = poly_planarity(ctx["fbx"])
        S.eq(f"{name}.polygons_simple", planarity["repeated_corners"], 0)
        S.check(f"{name}.polygons_planar", planarity["worst_planarity"] < 1e-3,
                planarity["worst_planarity"])

        S.note(name, {
            "triangles": saved["triangles"], "base": saved["base_triangles"],
            "points": stats["points"], "euler": stats["euler"],
            "boundary": stats["boundary"], "nonmanifold": stats["nonmanifold"],
            "volume_ratio": round(vol_ratio, 4), "area_ratio": round(area_ratio, 4),
            "cad_volume_mm3": round(cad["volume_mm3"], 1),
            "mesh_volume_mm3": round(stats["volume_m3"] * 1e9, 1),
            "planarity": planarity, "route":
                "cad" if saved["tree"][0]["surface_parameters"] else "mesh",
        })

    # holes must stay open in the editable polygon layer
    plate = one("plate_holes", "-holes")
    holes = [(x / 1000.0, -y / 1000.0)
             for x, y in ((15, 15), (85, 15), (15, 45), (85, 45), (50, 30))]
    covered = hole_centres_covered(plate["fbx"], holes)
    S.eq("plate.holes_stay_open", covered, [])
    S.note("plate.hole_check", {"covered": covered})

    # ---- deterministic output -------------------------------------------
    a = one("plate_holes", "-det1")
    b = one("plate_holes", "-det2")
    S.eq("determinism.same_key",
         a["saved"]["tree"][0]["variant"], b["saved"]["tree"][0]["variant"])
    S.eq("determinism.same_triangles", a["saved"]["triangles"], b["saved"]["triangles"])
    S.eq("determinism.identical_glb",
         hashlib.sha256(a["part"].read_bytes()).hexdigest(),
         hashlib.sha256(b["part"].read_bytes()).hexdigest())
    S.eq("determinism.identical_fbx",
         hashlib.sha256((a["root"] / "out.fbx").read_bytes()).hexdigest(),
         hashlib.sha256((b["root"] / "out.fbx").read_bytes()).hexdigest())

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

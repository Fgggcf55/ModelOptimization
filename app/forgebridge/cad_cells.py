"""CAD iso-curve cells for the second-stage mesh. Distances here are in STEP mm."""

import base64
import hashlib
import io
import math
import tempfile
import zlib
from pathlib import Path

import numpy as np
from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d, BRepAdaptor_Surface
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.GeomAbs import (
    GeomAbs_Plane,
    GeomAbs_Line,
    GeomAbs_Circle,
    GeomAbs_BSplineCurve,
)
from OCP.GeomAdaptor import GeomAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint, GCPnts_UniformAbscissa
from OCP.Standard import (
    Standard_ConstructionError,
    Standard_DomainError,
    Standard_Failure,
    Standard_NoSuchObject,
    Standard_NullObject,
    Standard_OutOfRange,
    Standard_RangeError,
    Standard_TypeMismatch,
)
from OCP.StdFail import StdFail_NotDone, StdFail_UndefinedDerivative, StdFail_UndefinedValue
from OCP.TopAbs import (
    TopAbs_FACE,
    TopAbs_WIRE,
    TopAbs_EDGE,
    TopAbs_FORWARD,
    TopAbs_REVERSED,
)
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Shape
from OCP.TopTools import TopTools_IndexedMapOfShape
from OCP.gp import gp_Pnt, gp_Vec

from .surface_settings import angular_limit, slider_angle


class UnsupportedSurface(ValueError):
    """The existing triangle reducer handles this entire material primitive."""


# MoI v5 MeshDialog opens on this angle and has no retention control: density is
# the angle alone. A wiring request at full retention must therefore sample at
# the MoI default instead of inheriting the slider's 3-degree dense endpoint.
MOI_DEFAULT_ANGLE = 12.0


# OCP registers these as independent Python exceptions, including OutOfRange.
# Limit recovery to optional CAD capture / resampling of one primitive.
CAD_CANDIDATE_ERRORS = (
    ValueError, RuntimeError, OverflowError, Standard_Failure, Standard_OutOfRange,
    Standard_DomainError, Standard_ConstructionError, Standard_RangeError,
    Standard_NullObject, Standard_NoSuchObject, Standard_TypeMismatch,
    StdFail_NotDone, StdFail_UndefinedValue, StdFail_UndefinedDerivative,
)


def _children(shape, kind, cast):
    it = TopExp_Explorer(shape, kind)
    while it.More():
        yield cast(it.Current())
        it.Next()


def _wire_edges(wire, face):
    it = BRepTools_WireExplorer(wire, face)
    while it.More():
        yield it.Current()
        it.Next()


def _domain_side(edge, face, bounds):
    curve = BRepAdaptor_Curve2d(edge, face)
    kind = curve.GetType()
    first, last = curve.FirstParameter(), curve.LastParameter()
    ends = np.array([curve.Value(t).Coord() for t in (first, last)])
    if kind == GeomAbs_Line:
        control = ends
    elif kind == GeomAbs_BSplineCurve:
        spline = curve.BSpline()
        control = np.array(
            [spline.Pole(i).Coord() for i in range(1, spline.NbPoles() + 1)]
        )
    else:
        raise UnsupportedSurface("non-isoparametric trim")
    bounds = np.asarray(bounds).reshape(2, 2)
    tol = np.maximum(1e-10, np.ptp(bounds, axis=1) * 1e-8)
    for fixed in (0, 1):
        moving = 1 - fixed
        if np.any(np.abs(np.sort(ends[:, moving]) - bounds[moving]) > tol[moving]):
            continue
        for at in (0, 1):
            if np.all(np.abs(control[:, fixed] - bounds[fixed, at]) <= tol[fixed]):
                return 2 * fixed + at, ends[0, moving] > ends[1, moving]
    raise UnsupportedSurface("trim cuts the UV rectangle")


def _plane(surf, bounds):
    if surf.GetType() == GeomAbs_Plane:
        return surf.Plane()
    from OCP.GeomAbs import GeomAbs_BSplineSurface, GeomAbs_BezierSurface

    if surf.GetType() not in (GeomAbs_BSplineSurface, GeomAbs_BezierSurface):
        return None
    from OCP.GeomLib import GeomLib_IsPlanarSurface

    check = GeomLib_IsPlanarSurface(surf.Surface().Surface(), 1e-8)
    if not check.IsPlanar():
        return None
    plane = check.Plan().Transformed(surf.Trsf())
    p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
    surf.D1((bounds[0] + bounds[1]) * 0.5, (bounds[2] + bounds[3]) * 0.5, p, du, dv)
    if np.dot(du.Crossed(dv).Coord(), plane.Axis().Direction().Coord()) < 0:
        plane.UReverse()
    return plane


def _faces(shape):
    edges = TopTools_IndexedMapOfShape()
    faces = []
    for f in _children(shape, TopAbs_FACE, TopoDS.Face_s):
        surf = BRepAdaptor_Surface(f)
        reverse = f.Orientation() == TopAbs_REVERSED
        face = TopoDS.Face_s(f.Oriented(TopAbs_FORWARD))
        wires = list(_children(face, TopAbs_WIRE, TopoDS.Wire_s))
        if not wires:
            raise UnsupportedSurface("no trim wires")
        outline = BRepTools.OuterWire_s(face)
        wires.sort(key=lambda w: not w.IsSame(outline))
        bounds = BRepTools.UVBounds_s(face)
        plane = _plane(surf, bounds)
        planar = plane is not None
        if not planar and len(wires) != 1:
            raise UnsupportedSurface("interior trim on curved face")
        loops, sides = [], {}
        for wire in wires:
            loop = []
            for edge in _wire_edges(wire, face):
                if BRep_Tool.Degenerated_s(edge):
                    raise UnsupportedSurface("parametric pole")
                key = edges.Add(edge)
                loop.append((key, edge.Orientation() == TopAbs_REVERSED))
                if not planar:
                    side, inverted = _domain_side(edge, face, bounds)
                    if side in sides:
                        raise UnsupportedSurface("split trim on one side")
                    sides[side] = key, inverted
            if not loop or len(loop) != sum(
                1 for _ in _children(wire, TopAbs_EDGE, TopoDS.Edge_s)
            ):
                raise UnsupportedSurface("incomplete trim wire")
            loops.append(loop)
        if not planar and len(sides) != 4:
            raise UnsupportedSurface("incomplete rectangular domain")
        faces.append((plane if planar else surf, bounds, reverse, loops, sides))
    return faces, edges


def _signature(points):
    # Compare CAD and glTF in the mesh definition's local frame; never join by name.
    pts = np.round(np.asarray(points, dtype=np.float32).astype(float) * 1e7).astype(
        "<i8"
    )
    return hashlib.sha256(np.unique(pts, axis=0).tobytes()).digest()


def capture(shape, faces, candidates):
    try:
        if not any(BRepAdaptor_Surface(f).GetType() != GeomAbs_Plane for f in faces):
            return
        _faces(shape)
        points, count = [], 0
        for face in faces:
            loc = TopLoc_Location()
            mesh = BRep_Tool.Triangulation_s(face, loc)
            if mesh is None:
                return
            trsf = loc.Transformation()
            points.extend(
                mesh.Node(i).Transformed(trsf).Coord()
                for i in range(1, mesh.NbNodes() + 1)
            )
            count += mesh.NbTriangles()
        signature = _signature(np.asarray(points) * 0.001)
        stream = io.BytesIO()
        BinTools.Write_s(shape, stream, False, False, BinTools_FormatVersion_CURRENT)
        data = base64.b64encode(zlib.compress(stream.getvalue())).decode("ascii")
        group = candidates.setdefault(count, {})
        if signature in group and group[signature] != data:
            group[signature] = (
                None  # Ambiguous overlapping definitions use the mesh fallback.
            )
        else:
            group[signature] = data
    except CAD_CANDIDATE_ERRORS:
        return


def bind(scene, candidates):
    bindings = {}
    for mi, mesh in enumerate(scene.data.get("meshes", [])):
        # A separately remeshed material would need its neighbours' boundary samples.
        if len(mesh["primitives"]) != 1:
            continue
        prim = mesh["primitives"][0]
        if prim.get("mode", 4) != 4 or "indices" not in prim:
            continue
        pool = candidates.get(scene.data["accessors"][prim["indices"]]["count"] // 3)
        if pool:
            data = pool.get(_signature(scene.accessor(prim["attributes"]["POSITION"])))
            if data:
                bindings[str(mi)] = data
    return bindings


def _parameters(curve, n, a, b):
    if curve.GetType() in (GeomAbs_Line, GeomAbs_Circle) or n == 1:
        return np.linspace(a, b, n + 1)
    sampling = GCPnts_UniformAbscissa(curve, n + 1, a, b, 1e-7)
    if not sampling.IsDone() or sampling.NbPoints() != n + 1:
        raise UnsupportedSurface("arc-length sampling failed")
    return np.array([sampling.Parameter(i) for i in range(1, n + 2)])


def _turn(vectors):
    vectors = np.asarray(vectors)
    lengths = np.linalg.norm(vectors, axis=1)
    if np.any(lengths <= 1e-15):
        raise UnsupportedSurface("singular tangent or normal")
    unit = vectors / lengths[:, None]
    return np.arccos(np.clip(np.sum(unit[1:] * unit[:-1], axis=1), -1.0, 1.0))


def _curve_count(curve, a, b, angle, small, rough, budget):
    kind = curve.GetType()
    if kind == GeomAbs_Line:
        return 1
    length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
    if kind == GeomAbs_Circle:
        # For a true circular arc, tangent change is exactly its parameter span.
        sweep = abs(b - a)
        for n in range(
            max(1, math.ceil(sweep / math.radians(0.95 * max(angle, rough)))),
            budget + 1,
        ):
            if sweep / n < math.radians(
                0.95 * angular_limit(angle, rough, small, length / n)
            ):
                return n
    else:
        n = 1
        while n <= budget:
            params = _parameters(curve, 4 * n, a, b)
            point, tangent = gp_Pnt(), gp_Vec()
            vectors = []
            for t in params:
                curve.D1(t, point, tangent)
                vectors.append(tangent.Coord())
            bend = _turn(vectors).reshape(n, 4).sum(axis=1)
            if np.max(bend) < math.radians(
                0.95 * angular_limit(angle, rough, small, length / n)
            ):
                return n
            n *= 2
    raise UnsupportedSurface("curve exceeds the source mesh budget")


def _iso(surf, bounds, axis, cross_fraction):
    (u0, u1), (v0, v1) = np.reshape(bounds, (2, 2))
    geometry = surf.Surface().Surface()
    line = (
        geometry.VIso(v0 + (v1 - v0) * cross_fraction)
        if axis == 0
        else geometry.UIso(u0 + (u1 - u0) * cross_fraction)
    )
    a, b = (u0, u1) if axis == 0 else (v0, v1)
    return GeomAdaptor_Curve(line, a, b), a, b


def _surface_points(surf, us, vs, reverse):
    p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
    pts, normals = [], []
    for u, v in zip(us, vs):
        surf.D1(float(u), float(v), p, du, dv)
        pts.append(p.Coord())
        normals.append(du.Crossed(dv).Coord())
    normals = np.asarray(normals)
    magnitudes = np.linalg.norm(normals, axis=1)
    if np.any(magnitudes < 1e-14):
        raise UnsupportedSurface("singular surface normal")
    return np.asarray(pts), normals * ((-1 if reverse else 1) / magnitudes[:, None])


def _axis_count(surf, bounds, axis, policy, budget):
    angle, small, rough = policy
    count = 1
    for fraction in (0.0, 0.5, 1.0):
        curve, a, b = _iso(surf, bounds, axis, fraction)
        n = _curve_count(curve, a, b, *policy, budget)
        while n <= budget:
            ts = _parameters(curve, 2 * n, a, b)
            other = bounds[(1 - axis) * 2 : (1 - axis) * 2 + 2]
            fixed = np.full_like(ts, other[0] + fraction * (other[1] - other[0]))
            pts, norm = _surface_points(
                surf, ts if axis == 0 else fixed, fixed if axis == 0 else ts, False
            )
            span = np.linalg.norm(np.diff(pts, axis=0), axis=1).reshape(n, 2).sum(1)
            turn = np.rad2deg(_turn(norm).reshape(n, 2).sum(1))
            limit = np.where((small > 0) & (span < small), max(angle, rough), angle)
            if np.all(turn <= limit + 1e-9):
                break
            n *= 2
        if n > budget:
            raise UnsupportedSurface("normal variation exceeds mesh budget")
        count = max(count, n)
    return count


def _edge_samples(edge, n):
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
    ts = _parameters(curve, n, curve.FirstParameter(), curve.LastParameter())
    pts = np.array([curve.Value(float(t)).Coord() for t in ts])
    # Repeated faces and distinct edges meeting a corner use the same CAD vertex.
    from OCP.TopExp import TopExp

    forward = TopoDS.Edge_s(edge.Oriented(TopAbs_FORWARD))
    for i, vertex in (
        (0, TopExp.FirstVertex_s(forward)),
        (-1, TopExp.LastVertex_s(forward)),
    ):
        if not vertex.IsNull():
            pts[i] = BRep_Tool.Pnt_s(vertex).Coord()
    return pts


def _plane_mesh(plane, reverse, loops, samples):
    from .polygon_merge import _triangulate

    bounds = []
    for loop in loops:
        pieces = [samples[k][::-1] if rev else samples[k] for k, rev in loop]
        if any(
            np.linalg.norm(p[-1] - q[0]) > 1e-6
            for p, q in zip(pieces, pieces[1:] + pieces[:1])
        ):
            raise UnsupportedSurface("disconnected planar trim")
        bounds.append(np.vstack([p[:-1] for p in pieces]))
    normal = np.array(plane.Axis().Direction().Coord()) * (-1 if reverse else 1)
    if len(bounds) == 1:
        pos = bounds[0]
        tri = _triangulate(pos)
        if tri is None:
            raise UnsupportedSurface("planar boundary triangulation failed")
        tri = np.asarray(tri, dtype=np.int64)
    else:
        from OCP.BRepBuilderAPI import (
            BRepBuilderAPI_MakePolygon,
            BRepBuilderAPI_MakeFace,
        )
        from OCP.BRepMesh import BRepMesh_IncrementalMesh

        maker = None
        for ring in bounds:
            wire = BRepBuilderAPI_MakePolygon()
            for v in ring:
                wire.Add(gp_Pnt(*v))
            wire.Close()
            if not wire.IsDone():
                raise UnsupportedSurface("invalid planar wire")
            if maker is None:
                maker = BRepBuilderAPI_MakeFace(plane, wire.Wire(), True)
            else:
                maker.Add(wire.Wire())
        face = maker.Face()
        BRepMesh_IncrementalMesh(face, 0.001, False, 0.2, False)
        loc = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face, loc)
        if mesh is None or not mesh.NbTriangles():
            raise UnsupportedSurface("trimmed plane did not triangulate")
        pos = np.array(
            [
                mesh.Node(i).Transformed(loc.Transformation()).Coord()
                for i in range(1, mesh.NbNodes() + 1)
            ]
        )
        tri = (
            np.array([mesh.Triangle(i).Get() for i in range(1, mesh.NbTriangles() + 1)])
            - 1
        )
    cross = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    if np.dot(cross.sum(0), normal) < 0:
        tri = tri[:, [0, 2, 1]]
    return pos, tri, np.tile(normal, (len(pos), 1))


def _grid_mesh(surf, bounds, reverse, sides, counts, samples):
    nv, nu = counts[sides[0][0]], counts[sides[2][0]]
    axes = []
    for axis, n in ((0, nu), (1, nv)):
        curve, a, b = _iso(surf, bounds, axis, 0.5)
        axes.append(_parameters(curve, n, a, b))
    uu, vv = np.meshgrid(*axes, indexing="xy")
    pos, normal = _surface_points(surf, uu.ravel(), vv.ravel(), reverse)
    ids = np.arange(len(pos)).reshape(nv + 1, nu + 1)
    for k, idx in enumerate((ids[:, 0], ids[:, -1], ids[0, :], ids[-1, :])):
        edge, inverted = sides[k]
        curve, a0, a1 = _iso(surf, bounds, 1 if k < 2 else 0, k % 2)
        moving = _parameters(curve, len(idx) - 1, a0, a1)
        fixed = np.full_like(moving, bounds[k])
        points, edge_normals = _surface_points(
            surf, fixed if k < 2 else moving, moving if k < 2 else fixed, reverse
        )
        shared = samples[edge][::-1] if inverted else samples[edge]
        tolerance = max(1e-5, np.linalg.norm(np.ptp(shared, axis=0)) * 1e-7)
        if np.linalg.norm(points - shared, axis=1).max() > tolerance:
            raise UnsupportedSurface("shared edge disagrees with the CAD surface")
        pos[idx], normal[idx] = shared, edge_normals
    a, b, c, d = (
        ids[:-1, :-1].ravel(),
        ids[:-1, 1:].ravel(),
        ids[1:, 1:].ravel(),
        ids[1:, :-1].ravel(),
    )
    if reverse:
        b, d = d, b
    tri = np.column_stack((a, b, c, a, c, d)).reshape(-1, 3)
    return pos, tri, normal


def _coordinate_key(point):
    return tuple(np.rint(point * 1e7).astype(np.int64))


def _seam_keys(edges, samples):
    from OCP.TopExp import TopExp

    vertices = TopTools_IndexedMapOfShape()
    keys = {}
    for key, pts in samples.items():
        edge = TopoDS.Edge_s(edges.FindKey(key).Oriented(TopAbs_FORWARD))
        ids = [(key, i) for i in range(len(pts))]
        for i, vertex in (
            (0, TopExp.FirstVertex_s(edge)),
            (-1, TopExp.LastVertex_s(edge)),
        ):
            if not vertex.IsNull():
                ids[i] = (0, vertices.Add(vertex))
        keys[key] = list(zip(map(_coordinate_key, pts), ids))
    return keys


def _append_face(p, t, n, loops, keys, smooth, ps, ns, seams):
    # Join only occurrences of a specific STEP edge sample / topological vertex.
    # FBX stores normals per corner, so even sharp material-local joins can share a control point.
    boundary = {}
    for loop in loops:
        for edge, _ in loop:
            for xyz, identity in keys[edge]:
                if xyz in boundary and boundary[xyz] != identity:
                    boundary[xyz] = None
                else:
                    boundary[xyz] = identity
    remap = []
    for xyz, normal in zip(p, n):
        identity = boundary.get(_coordinate_key(xyz))
        group = smooth.setdefault(identity, []) if identity is not None else []
        index = next((i for i in group if np.dot(normal, ns[i]) >= 1.0 - 1e-12), None)
        if index is None:
            index = len(ps)
            if group:
                seams.append([index, group[0]])
            ps.append(ps[group[0]] if group else xyz)
            ns.append(normal)
            group.append(index)
        remap.append(index)
    return np.asarray(remap)[t]


def _boundary_signature(p, t):
    # Evaluate the surface topology on geometric vertices, retaining shading splits in the file.
    _, ids = np.unique(
        np.round(p.astype(float) * 1e7).astype(np.int64), axis=0, return_inverse=True
    )
    faces = ids[t]
    used = np.unique(faces)
    edges = np.vstack((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
    keys, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    from .simplification import _components

    components = len(_components(faces, len(ids)))
    return (
        components,
        len(used) - len(keys) + len(faces),
        int((counts > 2).sum()),
        bool((counts == 1).any()),
    )


def _grid_counts(faces, edges, policy, budget):
    counts = {}
    parent = {i: i for i in range(1, edges.Size() + 1)}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for key in parent:
        curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
        counts[key] = _curve_count(
            curve, curve.FirstParameter(), curve.LastParameter(), *policy, budget
        )
    for surf, bounds, _, _, sides in faces:
        if not sides:
            continue
        for axis, pair in ((0, (2, 3)), (1, (0, 1))):
            a, b = (sides[i][0] for i in pair)
            parent[root(a)] = root(b)
            counts[a] = max(counts[a], _axis_count(surf, bounds, axis, policy, budget))
    maximum = {}
    for k, n in counts.items():
        maximum[root(k)] = max(maximum.get(root(k), 1), n)
    counts = {k: maximum[root(k)] for k in counts}
    estimate = sum(
        2 * counts[s[0][0]] * counts[s[2][0]]
        if s
        else sum(counts[k] for w in loops for k, _ in w) + 2 * len(loops) - 4
        for _, _, _, loops, s in faces
    )
    return counts, estimate


def _read_cached_shape(encoded):
    shape = TopoDS_Shape()
    if not isinstance(encoded, str):
        raise UnsupportedSurface("曲面记录编码无效")
    try:
        packed = zlib.decompress(base64.b64decode(encoded, validate=True))
    except (ValueError, zlib.error) as exc:
        raise UnsupportedSurface("曲面记录解码失败") from exc
    # The OCP 7.8 Python input-stream overload misreads some valid binary BReps.
    # Close the temporary file before OCCT opens it, including on Windows.
    try:
        with tempfile.TemporaryDirectory(prefix="forgebridge-cad-") as folder:
            path = Path(folder) / "surface.binbrep"
            path.write_bytes(packed)
            ok = BinTools.Read_s(shape, str(path))
    except (OSError, *CAD_CANDIDATE_ERRORS) as exc:
        raise UnsupportedSurface(f"读取曲面记录失败（{type(exc).__name__}）：{exc}") from exc
    if not ok or shape.IsNull():
        raise UnsupportedSurface("曲面记录没有可读取的 CAD 形体")
    return shape


def tessellate(encoded, source, triangles, ratio, settings):
    shape = _read_cached_shape(encoded)
    faces, edges = _faces(shape)
    angle, small, rough = settings
    policy = (angle or (MOI_DEFAULT_ANGLE if ratio >= 1. else slider_angle(ratio)), small, rough)
    budget = len(triangles)
    counts, estimate = _grid_counts(faces, edges, policy, budget)
    target = math.ceil(budget * ratio) + 2
    initial = policy[0]
    if angle == 0 and estimate > target and initial < 90.0:
        # A retained-triangle target is a ForgeBridge setting. Search the permitted angular
        # range using actual CAD cell counts; a manual angle always takes precedence.
        lo, hi = initial, 90.0
        counts, estimate = _grid_counts(faces, edges, (hi, small, rough), budget)
        if estimate <= target:
            while hi - lo > 0.25:
                mid = (lo + hi) * 0.5
                candidate, size = _grid_counts(
                    faces, edges, (mid, small, rough), budget
                )
                if size <= target:
                    hi, counts, estimate = mid, candidate, size
                else:
                    lo = mid
        policy = (hi, small, rough)
    if estimate >= budget:
        raise UnsupportedSurface("CAD cells would not reduce the source mesh")
    samples = {k: _edge_samples(edges.FindKey(k), n) for k, n in counts.items()}
    keys = _seam_keys(edges, samples)
    ps, ts, ns, runs, seams = [], [], [], [], []
    smooth = {}
    for surf, bounds, reverse, loops, sides in faces:
        p, t, n = (
            _grid_mesh(surf, bounds, reverse, sides, counts, samples)
            if sides
            else _plane_mesh(surf, reverse, loops, samples)
        )
        run = ["grid" if sides else "plane", len(t)]
        if not sides and len(loops) > 1:
            plane = surf.Position()
            run.append(
                [list(plane.XDirection().Coord()), list(plane.YDirection().Coord())]
            )
        runs.append(run)
        ts.append(_append_face(p, t, n, loops, keys, smooth, ps, ns, seams))
    p = np.asarray(np.vstack(ps) * 0.001, dtype=np.float32)
    t = np.vstack(ts)
    n = np.asarray(np.vstack(ns), dtype=np.float32)
    points = p[t].astype(float)
    cross = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    if not np.isfinite(p).all() or not np.all(
        np.einsum("ij,ij->i", cross, n[t].sum(1)) > 0
    ):
        raise UnsupportedSurface("winding or single-precision collapse")
    if _boundary_signature(source, triangles) != _boundary_signature(p, t):
        raise UnsupportedSurface("CAD trim connectivity differs from the baseline")
    return (
        p,
        t,
        n,
        {
            "component_metrics": [],
            "protected_components": 0,
            "cad_runs": runs,
            "cad_seams": seams,
            "cad_parameters": {
                "angle_deg": policy[0],
                "small_mm": small,
                "rough_angle_deg": rough,
                "slider_angle_deg": initial if angle == 0 else None,
                "budget_adjusted": policy[0] != initial,
                "grid_faces": sum(bool(s) for *_, s in faces),
                "plane_faces": sum(not s for *_, s in faces),
            },
        },
    )

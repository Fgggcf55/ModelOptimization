"""Recover meshing on an exact NURBS copy; retain original CAD topology and labels."""
import math

def _distance_to_triangles(point, vertices, edges, cross, cross_squared):
    """Exact point-to-triangle distance, vectorized over one repaired face."""
    import numpy as np
    relative = point - vertices[:, 0]
    a, b = edges
    aa = np.einsum('ij,ij->i', a, a)
    ab = np.einsum('ij,ij->i', a, b)
    bb = np.einsum('ij,ij->i', b, b)
    pa = np.einsum('ij,ij->i', relative, a)
    pb = np.einsum('ij,ij->i', relative, b)
    determinant = cross_squared
    u = (bb * pa - ab * pb) / determinant
    v = (aa * pb - ab * pa) / determinant
    inside = (u >= 0) & (v >= 0) & (u + v <= 1)
    plane = np.einsum('ij,ij->i', relative, cross) ** 2 / cross_squared
    distances = np.where(inside, plane, np.inf)
    for start, end in ((0, 1), (1, 2), (2, 0)):
        edge = vertices[:, end] - vertices[:, start]
        delta = point - vertices[:, start]
        parameter = np.clip(np.einsum('ij,ij->i', delta, edge) /
                            np.einsum('ij,ij->i', edge, edge), 0, 1)
        residual = delta - parameter[:, None] * edge
        distances = np.minimum(distances, np.einsum('ij,ij->i', residual, residual))
    return float(np.sqrt(max(0., distances.min())))



def _is_cone_pole(surface, uv):
    """Recognize only the numerical singularity of an analytic cone.

    This is a roundoff allowance for R + v*sin(alpha), not the CAD tolerance.
    A conical pole has no single surface normal; neighbouring sectors may keep
    distinct limiting normals at the same physical coordinate.
    """
    from OCP.Geom import Geom_ConicalSurface
    if not isinstance(surface, Geom_ConicalSurface):
        return False
    cone = surface.Cone()
    radial_term = float(uv[1]) * math.sin(cone.SemiAngle())
    radius = cone.RefRadius()
    if not all(math.isfinite(x) for x in (radial_term, radius)):
        return False
    roundoff = 64 * math.ulp(max(abs(radius), abs(radial_term)))
    return abs(radius + radial_term) <= roundoff


def _is_cone_pole_point(surface, point):
    """Confirm pole coordinates too: projection alone may snap nearby points."""
    from OCP.Geom import Geom_ConicalSurface
    if not isinstance(surface, Geom_ConicalSurface):
        return False
    cone = surface.Cone()
    sine = math.sin(cone.SemiAngle())
    if sine == 0:
        return False
    apex = cone.Apex()
    values = [cone.RefRadius(), cone.RefRadius() / sine,
              *cone.Location().Coord(), *apex.Coord(), *point.Coord()]
    if not all(math.isfinite(x) for x in values):
        return False
    roundoff = 64 * math.ulp(max(abs(x) for x in values))
    return point.Distance(apex) <= roundoff


def verify_surface(face, tri, linear, diagnostics=None):
    """Reject invalid repairs and bound sampled, bidirectional trimmed-face error.

    This is a repair acceptance check, not a proof of global Hausdorff error.
    It runs only on repaired faces, checks every mesh vertex/triangle, and adds
    deterministic CAD-domain and boundary samples to detect lost coverage.
    Poly_Triangulation stores the underlying surface's forward orientation;
    RWGltf applies the TopoDS face orientation later.
    """
    import numpy as np
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepTools import BRepTools
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.GeomLProp import GeomLProp_SLProps
    from OCP.TopAbs import TopAbs_IN, TopAbs_ON, TopAbs_EDGE, TopAbs_WIRE, TopAbs_FORWARD
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.TopLoc import TopLoc_Location
    from OCP.gp import gp_Pnt, gp_Pnt2d
    def fail(reason, **details):
        if diagnostics is not None and 'reason' not in diagnostics:
            diagnostics.update(reason=reason, **details)
        return None
    if not math.isfinite(linear) or linear <= 0 or tri is None:
        return fail('invalid_input')
    if tri.NbNodes() < 3 or tri.NbTriangles() < 1:
        return fail('empty_mesh')
    local = TopoDS.Face_s(face.Located(TopLoc_Location()).Oriented(TopAbs_FORWARD))
    surface = BRep_Tool.Surface_s(local)
    limit = linear * 1.0001 + 1e-7
    tolerance = max(1e-7, BRep_Tool.Tolerance_s(local))
    nodes = np.array([tri.Node(i).Coord() for i in range(1, tri.NbNodes() + 1)])
    if not np.isfinite(nodes).all():
        return fail('non_finite_vertex')
    indices = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)], dtype=np.int64) - 1
    if indices.min() < 0 or indices.max() >= len(nodes):
        return fail('indices_out_of_bounds')
    _, geometric_ids = np.unique(nodes, axis=0, return_inverse=True)
    if len(np.unique(np.sort(geometric_ids[indices], axis=1), axis=0)) != len(indices):
        return fail('duplicate_triangle_geometry')
    vertices = nodes[indices]
    edges = (vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0])
    cross = np.cross(*edges)
    cross_squared = np.einsum('ij,ij->i', cross, cross)
    edge_squared = np.einsum('ij,ij->i', edges[0], edges[0]) * np.einsum('ij,ij->i', edges[1], edges[1])
    # A relative threshold allows tiny valid parts but rejects collinear slivers.
    if np.any(cross_squared <= np.maximum(edge_squared * 1e-24, 1e-60)):
        return fail('degenerate_triangle')
    maximum = 0.
    cache = {}
    classifier = BRepClass_FaceClassifier()

    def project(coords):
        nonlocal maximum
        key = tuple(float(x) for x in coords)
        if key in cache:
            return cache[key]
        point = gp_Pnt(*key)
        projection = GeomAPI_ProjectPointOnSurf(point, surface)
        if not projection.NbPoints():
            return fail('surface_projection_failed')
        error = projection.LowerDistance()
        if not math.isfinite(error) or error > limit:
            return fail('surface_distance', error_mm=float(error), point_mm=list(key))
        u, v = projection.LowerDistanceParameters()
        classifier.Perform(local, gp_Pnt2d(u, v), tolerance)
        if classifier.State() not in (TopAbs_IN, TopAbs_ON):
            # A chord beside a curved trim may project just outside the domain.
            # Test its distance to the *trimmed face*, never the infinite surface.
            distance = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(point).Vertex(), local)
            if not distance.IsDone() or distance.Value() > limit:
                return fail('outside_trimmed_face', error_mm=float(distance.Value()) if distance.IsDone() else None)
            error = max(error, distance.Value())
        maximum = max(maximum, error)
        cache[key] = (u, v)
        return u, v

    def normal_at(uv, coords):
        if _is_cone_pole(surface, uv) and _is_cone_pole_point(surface, gp_Pnt(*[float(x) for x in coords])):
            return None
        props = GeomLProp_SLProps(surface, uv[0], uv[1], 1, 1e-9)
        return np.array(props.Normal().Coord()) if props.IsNormalDefined() else None

    for index, coords in enumerate(nodes, 1):
        uv = project(coords)
        if uv is None:
            return None
        if tri.HasNormals():
            normal = np.array(tri.Normal(index).Coord())
            if not np.isfinite(normal).all() or np.linalg.norm(normal) < 1e-12:
                return fail('invalid_normal', vertex_index=index)
            expected = normal_at(uv, coords)
            if expected is None and _is_cone_pole(surface, uv) and _is_cone_pole_point(surface, gp_Pnt(*[float(x) for x in coords])):
                # Sector normals differ at a singularity, but their axial
                # component still has the unique outward sign for this nappe.
                cone = surface.Cone()
                _, _, lower, upper = BRepTools.UVBounds_s(local)
                radial = cone.RefRadius() + (lower + upper) * .5 * math.sin(cone.SemiAngle())
                outward = -math.sin(cone.SemiAngle()) * (1 if radial >= 0 else -1)
                if float(normal @ np.array(cone.Axis().Direction().Coord())) * outward <= 0:
                    return fail('reversed_cone_pole_normal', vertex_index=index)
            if expected is not None and float(normal @ expected) <= 0:
                return fail('reversed_normal', vertex_index=index, dot=float(normal @ expected), point_mm=coords.tolist(), normal=normal.tolist(), expected_normal=expected.tolist(), uv=list(uv))
    for index, points in enumerate(vertices):
        for weights in ((1/3, 1/3, 1/3), (.5, .5, 0), (.5, 0, .5), (0, .5, .5)):
            uv = project(np.array(weights) @ points)
            if uv is None:
                return None
            if weights[0] == 1/3:
                expected = normal_at(uv, np.array(weights) @ points)
                if expected is not None and float(cross[index] @ expected) <= 0:
                    return fail('reversed_triangle_winding', triangle_index=index, points_mm=points.tolist(), cross_dot_normal=float(cross[index] @ expected))

    def covered(point):
        nonlocal maximum
        error = _distance_to_triangles(np.array(point.Coord()), vertices, edges, cross, cross_squared)
        maximum = max(maximum, error)
        return math.isfinite(error) and error <= limit

    # Reverse distance catches an entirely absent region whose surviving mesh
    # still lies perfectly on the original support surface.
    u0, u1, v0, v1 = BRepTools.UVBounds_s(local)
    if not all(math.isfinite(x) for x in (u0, u1, v0, v1)):
        return fail('invalid_uv_bounds')
    for u in np.linspace(u0, u1, 11):
        for v in np.linspace(v0, v1, 11):
            classifier.Perform(local, gp_Pnt2d(float(u), float(v)), tolerance)
            if classifier.State() in (TopAbs_IN, TopAbs_ON) and not covered(surface.Value(float(u), float(v))):
                return fail('missing_surface_coverage', error_mm=maximum, uv=[float(u),float(v)], point_mm=list(surface.Value(float(u),float(v)).Coord()))
    boundary = TopExp_Explorer(local, TopAbs_EDGE)
    while boundary.More():
        edge = TopoDS.Edge_s(boundary.Current())
        if not BRep_Tool.Degenerated_s(edge):
            curve = BRepAdaptor_Curve(edge)
            for parameter in np.linspace(curve.FirstParameter(), curve.LastParameter(), 5):
                if not covered(curve.Value(float(parameter))):
                    return fail('missing_boundary_coverage', error_mm=maximum, point_mm=list(curve.Value(float(parameter)).Coord()))
        boundary.Next()
    # A small off-centre hole can lie between all regular mesh/domain samples.
    # Sample every inner wire's UV neighbourhood as an additional negative-space
    # witness. The distance inequality avoids rejecting legitimate chord error.
    outer = BRepTools.OuterWire_s(local)
    wires = TopExp_Explorer(local, TopAbs_WIRE)
    while wires.More():
        wire = TopoDS.Wire_s(wires.Current())
        if not outer.IsNull() and wire.IsSame(outer):
            wires.Next()
            continue
        uv_points = []
        wire_edges = TopExp_Explorer(wire, TopAbs_EDGE)
        while wire_edges.More():
            curve = BRepAdaptor_Curve2d(TopoDS.Edge_s(wire_edges.Current()), local)
            for parameter in np.linspace(curve.FirstParameter(), curve.LastParameter(), 9):
                uv_points.append(curve.Value(float(parameter)).Coord())
            wire_edges.Next()
        if uv_points:
            bounds = np.array(uv_points)
            lo, hi = bounds.min(0), bounds.max(0)
            for u in np.linspace(lo[0], hi[0], 5):
                for v in np.linspace(lo[1], hi[1], 5):
                    classifier.Perform(local, gp_Pnt2d(float(u), float(v)), tolerance)
                    if classifier.State() in (TopAbs_IN, TopAbs_ON):
                        continue
                    point = surface.Value(float(u), float(v))
                    mesh_distance = _distance_to_triangles(np.array(point.Coord()), vertices, edges, cross, cross_squared)
                    distance = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(point).Vertex(), local)
                    if not distance.IsDone() or distance.Value() > mesh_distance + limit:
                        return fail('filled_hole_witness', cad_distance_mm=float(distance.Value()) if distance.IsDone() else None, mesh_distance_mm=mesh_distance)
        wires.Next()
    return maximum

def _remove_zero_area_triangles(tri):
    """Remove only exactly zero-area triangles, preserving every nonzero face.

    OCCT may emit a collapsed triangle at a conical pole. Keeping it causes a
    valid repaired surface to fail validation; dropping it changes no area.
    Coverage, trimming, winding and normals are still checked afterwards.
    """
    import numpy as np
    from OCP.Poly import Poly_Triangulation
    if tri is None or not tri.NbTriangles():
        return tri, 0
    points = np.array([tri.Node(i).Coord() for i in range(1, tri.NbNodes() + 1)])
    indices = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)], dtype=np.int64) - 1
    if indices.min() < 0 or indices.max() >= len(points) or not np.isfinite(points).all():
        return tri, 0
    vertices = points[indices]
    cross = np.cross(vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0])
    keep = np.flatnonzero(np.any(cross != 0., axis=1))
    removed = len(indices) - len(keep)
    if not removed or not len(keep):
        return tri, 0
    cleaned = Poly_Triangulation(tri.NbNodes(), len(keep), tri.HasUVNodes(), tri.HasNormals())
    for index in range(1, tri.NbNodes() + 1):
        cleaned.SetNode(index, tri.Node(index))
        if tri.HasUVNodes():
            cleaned.SetUVNode(index, tri.UVNode(index))
        if tri.HasNormals():
            cleaned.SetNormal(index, tri.Normal(index))
    for index, original in enumerate(keep, 1):
        cleaned.SetTriangle(index, tri.Triangle(int(original) + 1))
    cleaned.Deflection(tri.Deflection())
    return cleaned, removed


def split_closed_face(face,linear,angle,diagnostics=None):
    from OCP.ShapeUpgrade import ShapeUpgrade_ShapeDivideClosed
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopoDS import TopoDS
    from OCP.BRep import BRep_Tool,BRep_Builder
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepLib import BRepLib_ToolTriangulatedShape
    from OCP.TopLoc import TopLoc_Location
    from OCP.Poly import Poly_Triangulation,Poly_Triangle
    splitter=ShapeUpgrade_ShapeDivideClosed(face);splitter.SetNbSplitPoints(1)
    if not splitter.Perform():return False
    shape=splitter.Result();it=TopExp_Explorer(shape,TopAbs_FACE);patches=[]
    while it.More():patches.append(TopoDS.Face_s(it.Current()));it.Next()
    if len(patches)<2:return False
    BRepMesh_IncrementalMesh(shape,linear,False,math.radians(angle),False)
    meshes=[];node_count=triangle_count=0
    for patch in patches:
        location=TopLoc_Location();tri=BRep_Tool.Triangulation_s(patch,location)
        if tri is None or not tri.NbTriangles():return False
        BRepLib_ToolTriangulatedShape.ComputeNormals_s(patch,tri)
        delta=face.Location().Transformation().Inverted().Multiplied(location.Transformation())
        meshes.append((tri,delta));node_count+=tri.NbNodes();triangle_count+=tri.NbTriangles()
    merged=Poly_Triangulation(node_count,triangle_count,False,True);node_offset=triangle_offset=0
    for tri,delta in meshes:
        for index in range(1,tri.NbNodes()+1):
            merged.SetNode(node_offset+index,tri.Node(index).Transformed(delta))
            merged.SetNormal(node_offset+index,tri.Normal(index).Transformed(delta))
        for index in range(1,tri.NbTriangles()+1):merged.SetTriangle(triangle_offset+index,Poly_Triangle(*[i+node_offset for i in tri.Triangle(index).Get()]))
        node_offset+=tri.NbNodes();triangle_offset+=tri.NbTriangles()
    merged.Deflection(linear)
    merged, removed = _remove_zero_area_triangles(merged)
    if diagnostics is not None and removed:
        diagnostics['removed_zero_area_triangles'] = removed
    error=verify_surface(face,merged,linear,diagnostics)
    if error is None:return False
    BRep_Builder().UpdateFace(face,merged,True)
    return {'method':'closed_surface_split','max_checked_error_mm':error}

def recover_face(face, linear, angle, diagnostics=None):
    attempts = []
    if diagnostics is not None:
        diagnostics['attempts'] = attempts
    for method in ('closed_surface_split', 'exact_nurbs_face_remesh', 'analytic_full_cone_fan', 'fine_trimmed_plane_remesh'):
        factors = (.025,) if method == 'fine_trimmed_plane_remesh' else ((1.,) if method == 'analytic_full_cone_fan' else (1., .25))
        for factor in factors:
            attempt = {'method': method, 'linear_mm': linear * factor}
            attempts.append(attempt)
            try:
                if method == 'closed_surface_split':
                    result = split_closed_face(face, linear * factor, angle, attempt)
                elif method == 'analytic_full_cone_fan':
                    result = remesh_full_cone(face, linear * factor, angle, attempt)
                elif method == 'fine_trimmed_plane_remesh':
                    result = remesh_fine_plane(face, linear * factor, angle, attempt)
                else:
                    accepted = remesh_nurbs(face, [face], linear * factor, angle, attempt)
                    result = {'method': method, 'max_checked_error_mm': attempt.get('max_checked_error_mm')} if accepted else False
                attempt['accepted'] = bool(result)
                if result:
                    if attempt.get('removed_zero_area_triangles'):
                        result['removed_zero_area_triangles'] = attempt['removed_zero_area_triangles']
                    return result
                attempt.setdefault('reason', 'meshing_or_split_did_not_produce_accepted_mesh')
            except Exception as exc:
                attempt.update(accepted=False, reason='exception', exception_type=type(exc).__name__, message=str(exc))
    return False


def _nurbs_candidate(original, mapped, diagnostics=None):
    """Copy one mapped mesh into the original face's local coordinates."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepLib import BRepLib_ToolTriangulatedShape
    from OCP.TopoDS import TopoDS
    from OCP.TopLoc import TopLoc_Location
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_BSplineSurface, GeomAbs_BezierSurface
    location = TopLoc_Location()
    tri = BRep_Tool.Triangulation_s(mapped, location)
    if tri is None or not tri.NbTriangles():
        return None
    BRepLib_ToolTriangulatedShape.ComputeNormals_s(mapped, tri)
    tri = tri.Copy()
    delta = original.Location().Transformation().Inverted().Multiplied(location.Transformation())
    identity = all(abs(delta.Value(i,j) - (1 if i == j else 0)) < 1e-12 for i in range(1,4) for j in range(1,5))
    if not identity:
        for index in range(1, tri.NbNodes() + 1):
            tri.SetNode(index, tri.Node(index).Transformed(delta))
            if tri.HasNormals():
                tri.SetNormal(index, tri.Normal(index).Transformed(delta))
    if BRepAdaptor_Surface(original).GetType() in (GeomAbs_BSplineSurface, GeomAbs_BezierSurface):
        from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
        from OCP.GeomLProp import GeomLProp_SLProps
        surface = BRep_Tool.Surface_s(TopoDS.Face_s(original.Located(TopLoc_Location())))
        for index in range(1, tri.NbNodes() + 1):
            projection = GeomAPI_ProjectPointOnSurf(tri.Node(index), surface)
            if projection.NbPoints():
                u, v = projection.LowerDistanceParameters()
                props = GeomLProp_SLProps(surface, u, v, 1, 1e-9)
                if props.IsNormalDefined():
                    tri.SetNormal(index, props.Normal())
    # Converted UV parameters must never be attached to the source surface.
    tri.RemoveUVNodes()
    tri, removed = _remove_zero_area_triangles(tri)
    if diagnostics is not None and removed:
        diagnostics['removed_zero_area_triangles'] = diagnostics.get('removed_zero_area_triangles', 0) + removed
    return tri


def remesh_nurbs(shape, faces, linear, angle, diagnostics=None):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS
    maker = BRepBuilderAPI_NurbsConvert(shape, True)
    converted = maker.Shape()
    BRepMesh_IncrementalMesh(converted, linear, False, math.radians(angle), False)
    candidates = []
    for original in faces:
        tri = _nurbs_candidate(original, TopoDS.Face_s(maker.ModifiedShape(original)), diagnostics)
        if tri is None:
            if diagnostics is not None:
                diagnostics['reason'] = 'missing_triangulation'
            return False
        error = verify_surface(original, tri, linear, diagnostics)
        if error is None:
            return False
        if diagnostics is not None:
            diagnostics['max_checked_error_mm'] = max(diagnostics.get('max_checked_error_mm', 0.), error)
        candidates.append((original, tri))
    builder = BRep_Builder()
    for face, tri in candidates:
        builder.UpdateFace(face, tri, True)
    return True


def remesh_nurbs_clean_part(shape, faces, linear, angle, verify_indices=None):
    """Prepare consistently meshed candidates without changing the input part.

    Returns (candidates, quality). Candidates include diagnostic failures so QA
    can inspect them on a disposable copy. Production callers must only attach
    them when quality['accepted'] is true. Passing verify_indices is for scoped
    experiments; it never reports complete acceptance unless all faces passed.
    """
    import time
    from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS
    started = time.perf_counter()
    maker = BRepBuilderAPI_NurbsConvert(shape, True)
    converted = maker.Shape()
    BRepTools.Clean_s(converted)
    mesher = BRepMesh_IncrementalMesh(converted, linear, False, math.radians(angle), False)
    mesh_seconds = time.perf_counter() - started
    selected = set(range(len(faces))) if verify_indices is None else set(verify_indices)
    if not selected.issubset(range(len(faces))):
        raise ValueError('Verification face index is out of range')
    candidates, results, failed = [], [], []
    for index, original in enumerate(faces):
        tri = _nurbs_candidate(original, TopoDS.Face_s(maker.ModifiedShape(original)))
        if tri is None:
            failed.append({'face_index': index, 'reason': 'missing_triangulation'})
            continue
        candidates.append((original, tri))
        if index in selected:
            detail = {'face_index': index}
            error = verify_surface(original, tri, linear, detail)
            if error is None:
                failed.append(detail)
            else:
                results.append({'face_index': index, 'max_checked_error_mm': error})
    quality = {'method': 'clean_whole_part_nurbs', 'part_faces': len(faces),
               'candidate_faces': len(candidates), 'checked_faces': len(selected),
               'all_faces_checked': len(selected) == len(faces),
               'accepted': not failed and len(candidates) == len(faces) and len(selected) == len(faces),
               'failed_faces': failed, 'checks': results,
               'mesher_status_flags': mesher.GetStatusFlags(),
               'mesh_seconds': mesh_seconds, 'elapsed_seconds': time.perf_counter() - started,
               'limitation': 'Finite trimmed-face, boundary and hole sampling; not a certified global error bound.'}
    return candidates, quality


def _full_cone_candidate(face, linear, angle):
 """Only a complete one-wire analytic cone cap; never arbitrary hole filling.

 Prove the trimming is one degenerate pole, one seam used twice, and a
 gap-free circular rim at a single axial parameter before building the fan.
 The caller still runs the full trimmed-face acceptance check.
 """
 import numpy as np
 from OCP.BRep import BRep_Tool
 from OCP.BRepAdaptor import BRepAdaptor_Surface, BRepAdaptor_Curve, BRepAdaptor_Curve2d
 from OCP.BRepCheck import BRepCheck_Analyzer
 from OCP.BRepTools import BRepTools
 from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Line, GeomAbs_Circle
 from OCP.GeomLProp import GeomLProp_SLProps
 from OCP.Poly import Poly_Triangulation, Poly_Triangle
 from OCP.TopAbs import TopAbs_EDGE, TopAbs_VERTEX, TopAbs_WIRE, TopAbs_FORWARD, TopAbs_REVERSED
 from OCP.TopExp import TopExp_Explorer
 from OCP.TopLoc import TopLoc_Location
 from OCP.TopoDS import TopoDS
 from OCP.gp import gp_Dir
 def children(shape, kind):
  it=TopExp_Explorer(shape,kind);result=[]
  while it.More():result.append(it.Current());it.Next()
  return result
 report={'method':'analytic_full_cone_fan'}
 def fail(reason):report['reason']=reason;return None,report
 if face.Orientation() not in (TopAbs_FORWARD, TopAbs_REVERSED):
  return fail('unsupported_face_orientation')
 if not all(math.isfinite(x) and x>0 for x in (linear,angle)):
  return fail('invalid_resolution')
 local=TopoDS.Face_s(face.Located(TopLoc_Location()).Oriented(TopAbs_FORWARD));ad=BRepAdaptor_Surface(local)
 if ad.GetType()!=GeomAbs_Cone:return fail('not_analytic_cone')
 if len(children(local,TopAbs_WIRE))!=1:return fail('requires_one_wire')
 if not BRepCheck_Analyzer(local).IsValid():return fail('invalid_source_face')
 u0,u1,v0,v1=BRepTools.UVBounds_s(local);eps=1e-8
 if not all(math.isfinite(x) for x in (u0,u1,v0,v1)):return fail('invalid_uv_bounds')
 if abs(u1-u0-2*math.pi)>eps:return fail('requires_full_period')
 cone=ad.Cone();surface=BRep_Tool.Surface_s(local);apex=cone.Apex();tol=max(1e-7,BRep_Tool.Tolerance_s(local))
 geometry_budget=min(tol,linear*.1)
 degen=[];seams=[];arcs=[]
 for item in children(local,TopAbs_EDGE):
  edge=TopoDS.Edge_s(item);pc=BRepAdaptor_Curve2d(edge,local)
  if pc.GetType()!=GeomAbs_Line:return fail('requires_linear_pcurves')
  ta,tb=pc.FirstParameter(),pc.LastParameter();pa=np.array(pc.Value(ta).Coord());pb=np.array(pc.Value(tb).Coord())
  if BRep_Tool.Degenerated_s(edge):
   if abs(pa[1]-pb[1])>eps or abs(abs(pa[0]-pb[0])-2*math.pi)>eps:return fail('invalid_pole_edge')
   degen.append((edge,float(pa[1])))
  elif BRep_Tool.IsClosed_s(edge,local):
   if abs(pa[0]-pb[0])>eps or abs(abs(pa[1]-pb[1])-(v1-v0))>eps:return fail('invalid_seam')
   if min(abs(pa[0]-u0),abs(pa[0]-u1))>eps:return fail('interior_seam')
   if BRepAdaptor_Curve(edge).GetType()!=GeomAbs_Line:return fail('nonlinear_seam')
   seams.append(edge)
  else:
   curve=BRepAdaptor_Curve(edge)
   if curve.GetType()!=GeomAbs_Circle or abs(pa[1]-pb[1])>eps or abs(pa[0]-pb[0])<=eps:return fail('noncircular_or_oblique_trim')
   if abs(abs(pb[0]-pa[0])-abs(tb-ta))>eps:return fail('nonunit_circular_parameterization')
   if pa[0]>pb[0]:pa,pb,ta,tb=pb,pa,tb,ta
   arcs.append((float(pa[0]),float(pb[0]),float(pa[1]),edge,curve,ta,tb))
 if (len(degen)!=1 or len(seams)!=2 or not seams[0].IsSame(seams[1]) or
     {seams[0].Orientation(),seams[1].Orientation()}!={TopAbs_FORWARD,TopAbs_REVERSED} or not arcs):
  return fail('requires_pole_seam_and_circular_rim')
 vp=degen[0][1];vb=arcs[0][2]
 if min(abs(vp-v0),abs(vp-v1))>eps or min(abs(vb-v0),abs(vb-v1))>eps or abs(vp-vb)<=eps:return fail('invalid_axial_domain')
 if any(abs(a[2]-vb)>eps for a in arcs):return fail('multiple_rim_levels')
 arcs.sort(key=lambda a:a[0]);cursor=u0
 for a in arcs:
  if abs(a[0]-cursor)>eps or a[1]<=a[0]:return fail('rim_parameter_gap_or_overlap')
  cursor=a[1]
 if abs(cursor-u1)>eps:return fail('incomplete_rim')
 # Degenerate CAD edge identifies the unique pole independently of UV rounding.
 vertices=[TopoDS.Vertex_s(v) for v in children(degen[0][0],TopAbs_VERTEX)]
 if not vertices:return fail('missing_pole_vertex')
 pole=BRep_Tool.Pnt_s(vertices[0]);pole_error=pole.Distance(apex)
 if any(not v.IsSame(vertices[0]) for v in vertices) or pole_error>geometry_budget:return fail('ambiguous_or_displaced_pole')
 radius=cone.RefRadius()+vb*math.sin(cone.SemiAngle())
 if radius<=tol or abs(cone.RefRadius()+vp*math.sin(cone.SemiAngle()))>tol:return fail('invalid_cone_radius')
 # Bound the circular chord error over every generator, not just samples.
 chord_angle=2*math.acos(max(-1.,1-min(linear*.5/radius,1.)))
 step=min(math.radians(angle),chord_angle,math.pi/4)
 if not math.isfinite(step) or step<=0:return fail('invalid_resolution')
 if sum(max(1,int(math.ceil((b-a)/step))) for a,b,*_ in arcs)>50000:return fail('candidate_resolution_limit')
 expected_center=np.array(cone.Location().Coord())+vb*math.cos(cone.SemiAngle())*np.array(cone.Axis().Direction().Coord())
 for a,b,v,edge,curve,ta,tb in arcs:
  circle=curve.Circle()
  if (np.linalg.norm(np.array(circle.Location().Coord())-expected_center)>geometry_budget or
      abs(circle.Radius()-radius)>geometry_budget or
      np.linalg.norm(np.cross(circle.Axis().Direction().Coord(),cone.Axis().Direction().Coord()))*radius>geometry_budget):
   return fail('rim_circle_not_coaxial_with_cone')
 points=[];uvs=[];max_chord=0.;max_curve_surface=0.
 for a,b,v,edge,curve,ta,tb in arcs:
  count=max(1,int(math.ceil((b-a)/step)));max_chord=max(max_chord,radius*(1-math.cos((b-a)/(2*count))))
  for j in range(count):
   fraction=j/count;u=a+(b-a)*fraction;t=ta+(tb-ta)*fraction;p=curve.Value(t)
   error=p.Distance(surface.Value(u,v));max_curve_surface=max(max_curve_surface,error)
   if error>geometry_budget:return fail('rim_curve_not_on_cone')
   points.append(p);uvs.append((u,v))
 n=len(points)
 # Keep a separate normal at the same pole coordinate for each angular sector.
 # Geometry stays a fan; no skinny interior ring or finite-area holes are added.
 tri=Poly_Triangulation(2*n,n,False,True)
 for i,(p,(u,v)) in enumerate(zip(points,uvs),1):
  normal=GeomLProp_SLProps(surface,u,v,1,1e-9).Normal()
  tri.SetNode(i,p);tri.SetNormal(i,normal)
 orientation=None
 for i in range(n):
  j=(i+1)%n;coords=np.array([pole.Coord(),points[i].Coord(),points[j].Coord()])
  cross=np.cross(coords[1]-coords[0],coords[2]-coords[0])
  midu=(uvs[i][0]+(uvs[j][0] if j else u1))/2
  sector_normal=GeomLProp_SLProps(surface,midu,(vp+vb)/2,1,1e-9).Normal()
  expected=np.array(sector_normal.Coord());sign=1 if float(cross@expected)>0 else -1
  if orientation is None:orientation=sign
  if sign!=orientation:return fail('analytic_fan_changes_orientation')
  pole_index=n+i+1
  tri.SetNode(pole_index,pole);tri.SetNormal(pole_index,sector_normal)
  ids=(pole_index,i+1,j+1) if orientation>0 else (pole_index,j+1,i+1)
  tri.SetTriangle(i+1,Poly_Triangle(*ids))
 tri.Deflection(linear)
 report.update(triangles=n,rim_edges=len(arcs),circular_chord_bound_mm=max_chord,pole_discrepancy_mm=pole_error,max_rim_discrepancy_mm=max_curve_surface,cone_tolerance_mm=tol,complete_rim_parameter_coverage=True,pole_sector_normals=n)
 check={};error=verify_surface(face,tri,linear,check);report.update(max_checked_error_mm=error,check=check)
 if error is None:
  report['reason']=check.get('reason','strict_verification_failed')
  return None,report
 return tri,report


def remesh_full_cone(face, linear, angle, diagnostics=None):
    """Attach a strictly validated full-cone candidate as a final fallback."""
    from OCP.BRep import BRep_Builder
    tri, report = _full_cone_candidate(face, linear, angle)
    if diagnostics is not None:
        diagnostics.update(report)
    if tri is None:
        return False
    BRep_Builder().UpdateFace(face, tri, True)
    return report


def remesh_fine_plane(face, linear, angle, diagnostics=None):
    """One final, strictly checked retry for narrow planar trim cusps.

    OCCT can truncate the zero-angle tip of two tangent circular trim edges.
    This bounded retry works on a cleaned exact NURBS copy. It accepts against
    the finer requested resolution itself, never a relaxed error threshold.
    """
    from OCP.BRep import BRep_Builder
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.TopoDS import TopoDS
    if BRepAdaptor_Surface(face).GetType() != GeomAbs_Plane:
        if diagnostics is not None:
            diagnostics['reason'] = 'not_analytic_plane'
        return False
    maker = BRepBuilderAPI_NurbsConvert(face, True)
    converted = maker.Shape()
    BRepTools.Clean_s(converted)
    mesher = BRepMesh_IncrementalMesh(converted, linear, False, math.radians(angle), False)
    if diagnostics is not None:
        diagnostics.update(clean_nurbs_copy=True, mesher_status_flags=mesher.GetStatusFlags())
    tri = _nurbs_candidate(face, TopoDS.Face_s(maker.ModifiedShape(face)), diagnostics)
    if tri is None:
        if diagnostics is not None:
            diagnostics['reason'] = 'missing_triangulation'
        return False
    error = verify_surface(face, tri, linear, diagnostics)
    if error is None:
        return False
    BRep_Builder().UpdateFace(face, tri, True)
    result = {'method': 'fine_trimmed_plane_remesh', 'linear_mm': linear,
              'max_checked_error_mm': error}
    if diagnostics is not None:
        diagnostics['max_checked_error_mm'] = error
    return result

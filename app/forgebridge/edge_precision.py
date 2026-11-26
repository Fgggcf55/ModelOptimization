"""Narrow, reversible coarsening of redundant samples on tiny shared circles.

This changes only an existing mesh boundary sampling, never B-rep curves or CAD
vertices. Both owner faces must expose the same four-node circular edge and a
three-triangle disk. Its two interior samples may be removed only when replacing
that disk by one triangle has a proven piecewise-linear displacement bound below
the source edge tolerance. Unsupported cavities are reported, not repaired.
"""
import math
from collections import Counter
import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.GeomAbs import GeomAbs_Circle
from OCP.GeomLProp import GeomLProp_SLProps
from OCP.Poly import Poly_Triangulation, Poly_Triangle
from OCP.TopAbs import TopAbs_FACE, TopAbs_EDGE, TopAbs_FORWARD, TopAbs_IN, TopAbs_ON
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt, gp_Pnt2d
from .triangulation_update import replace_triangulations


class EdgePrecisionRejected(ValueError):
    pass


def _subshapes(shape, kind):
    it = TopExp_Explorer(shape, kind)
    while it.More():
        yield it.Current()
        it.Next()


def _mesh(face, unit_scale):
    location = TopLoc_Location()
    tri = BRep_Tool.Triangulation_s(face, location)
    if tri is None or not tri.NbTriangles():
        raise EdgePrecisionRejected('owner_missing_triangulation')
    points = np.array([tri.Node(i).Coord() for i in range(1, tri.NbNodes()+1)])
    world = np.array([tri.Node(i).Transformed(location.Transformation()).Coord()
                      for i in range(1, tri.NbNodes()+1)])
    indices = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles()+1)], dtype=np.int64)-1
    quantized = (world*unit_scale).astype(np.float32).astype(float)*(1.0/unit_scale)
    return dict(face=face, tri=tri, loc=location, points=points, world=world,
                triangles=indices, quantized=quantized)


def _zero_indices(points, triangles):
    p = points[triangles]
    return np.flatnonzero(np.all(np.cross(p[:, 1]-p[:, 0], p[:, 2]-p[:, 0]) == 0, axis=1))


def _polygon(edge, mesh):
    polygon = BRep_Tool.PolygonOnTriangulation_s(edge, mesh['tri'], mesh['loc'])
    if polygon is None or not polygon.HasParameters():
        raise EdgePrecisionRejected('missing_native_polygon_parameters')
    if BRep_Tool.IsClosed_s(edge, mesh['face']):
        raise EdgePrecisionRejected('target_edge_is_periodic_seam')
    nodes = [polygon.Node(i)-1 for i in range(1, polygon.NbNodes()+1)]
    parameters = [polygon.Parameter(i) for i in range(1, polygon.NbNodes()+1)]
    if len(nodes) != 4 or len(set(nodes)) != 4:
        raise EdgePrecisionRejected('requires_four_distinct_boundary_samples')
    if not all(math.isfinite(x) for x in parameters) or not all(a < b for a,b in zip(parameters[:-1], parameters[1:])):
        raise EdgePrecisionRejected('nonmonotonic_native_parameters')
    return polygon, nodes, parameters


def _boundary(triangles):
    counts = Counter(tuple(sorted((int(t[k]), int(t[(k+1)%3])))) for t in triangles for k in range(3))
    if any(v > 2 for v in counts.values()):
        raise EdgePrecisionRejected('nonmanifold_local_patch')
    return [(int(t[k]), int(t[(k+1)%3])) for t in triangles for k in range(3)
            if counts[tuple(sorted((int(t[k]), int(t[(k+1)%3]))))] == 1]


def _ring(boundary):
    outgoing = {}
    for a,b in boundary:
        if a in outgoing: raise EdgePrecisionRejected('patch_boundary_branches')
        outgoing[a] = b
    start = boundary[0][0]; ring = [start]
    while True:
        if ring[-1] not in outgoing: raise EdgePrecisionRejected('patch_boundary_open')
        node = outgoing[ring[-1]]
        if node == start: break
        if node in ring: raise EdgePrecisionRejected('patch_boundary_multiple_loops')
        ring.append(node)
    if len(ring) != len(boundary): raise EdgePrecisionRejected('patch_boundary_has_hole')
    return ring


def _build_candidate(edge, mesh, nodes, parameters, tolerance, linear, unit_scale):
    """Retriangulate a five-node disk; no geometric welding or triangle filtering."""
    tri = mesh['tri']; old = mesh['triangles']; removed = set(nodes[1:-1])
    if not tri.HasUVNodes(): raise EdgePrecisionRejected('missing_uv_nodes')
    mask = np.array([bool(removed.intersection(map(int,t))) for t in old])
    patch = old[mask]
    if len(patch) != 3: raise EdgePrecisionRejected('unsupported_cavity_triangle_count')
    ring = _ring(_boundary(patch))
    if len(ring) != 5 or set(ring) != set(patch.flatten()) or not removed.issubset(ring):
        raise EdgePrecisionRejected('cavity_not_five_vertex_disk')
    new_ring = [node for node in ring if node not in removed]
    if len(new_ring) != 3 or not set((nodes[0],nodes[-1])).issubset(new_ring):
        raise EdgePrecisionRejected('cavity_does_not_preserve_endpoints')
    # Every deleted sample belongs exclusively to this CAD edge. The transaction
    # layer independently rejects removal of any other polygon endpoint.
    for raw in _subshapes(mesh['face'], TopAbs_EDGE):
        other = TopoDS.Edge_s(raw)
        if other.IsSame(edge): continue
        p = BRep_Tool.PolygonOnTriangulation_s(other,tri,mesh['loc'])
        if p is not None and any(p.Node(i)-1 in removed for i in range(1,p.NbNodes()+1)):
            raise EdgePrecisionRejected('sample_owned_by_another_cad_edge')
    points = mesh['points']; a,b = points[[nodes[0],nodes[-1]]]
    segment = b-a; squared = float(segment@segment)
    if squared <= 0: raise EdgePrecisionRejected('cad_endpoints_coincide')
    fractions = [float((points[i]-a)@segment/squared) for i in nodes]
    if not all(0 <= x <= 1 for x in fractions) or not all(x < y for x,y in zip(fractions[:-1],fractions[1:])):
        raise EdgePrecisionRejected('boundary_sample_order_not_preserved')
    bound = max(float(np.linalg.norm(points[i]-(a+f*segment))) for i,f in zip(nodes,fractions))
    if bound > tolerance:
        raise EdgePrecisionRejected('piecewise_linear_displacement_exceeds_source_tolerance')
    # Map all five patch nodes to barycentric coordinates of the replacement.
    # Each old triangle maps nonnegatively and their areas sum to exactly one
    # triangle (within arithmetic roundoff): a continuous surjective patch map.
    # Maximum vertex displacement therefore bounds the entire mesh-to-mesh
    # Hausdorff distance, not merely the sampled CAD distances below.
    opposite = next(i for i in new_ring if i not in (nodes[0], nodes[-1]))
    xy = {i: np.array((f,0.)) for i,f in zip(nodes,fractions)}
    xy[opposite] = np.array((0.,1.))
    def orient(t):
        x,y,z = [xy[int(i)] for i in t]
        return float(np.linalg.det(np.stack([y-x,z-x])))
    sign = 1 if orient(new_ring) > 0 else -1
    mapped = [sign*orient(t) for t in patch]
    if min(mapped) < -1e-14 or abs(sum(mapped)-1) > 1e-12:
        raise EdgePrecisionRejected('patch_map_is_not_orientation_preserving_cover')
    if any(set(map(int,t))==set(new_ring) for t in old[~mask]):
        raise EdgePrecisionRejected('replacement_duplicates_existing_triangle')
    new_local = points[new_ring]
    new_quantized = mesh['quantized'][new_ring]
    if len(_zero_indices(points,np.array([new_ring]))) or len(_zero_indices(mesh['quantized'],np.array([new_ring]))):
        raise EdgePrecisionRejected('replacement_still_degenerate')
    local_face = TopoDS.Face_s(mesh['face'].Located(TopLoc_Location()).Oriented(TopAbs_FORWARD))
    surface = BRep_Tool.Surface_s(local_face)
    uv = np.array([tri.UVNode(i+1).Coord() for i in new_ring])
    # Check actual geometric cross products, never smooth vertex NORMAL alone.
    center_uv = uv.mean(axis=0)
    props = GeomLProp_SLProps(surface,float(center_uv[0]),float(center_uv[1]),1,1e-12)
    if not props.IsNormalDefined(): raise EdgePrecisionRejected('undefined_cad_normal')
    normal = np.array(props.Normal().Coord())
    native_cross = np.cross(new_local[1]-new_local[0],new_local[2]-new_local[0])
    quantized_local = []
    inverse = mesh['loc'].Transformation().Inverted()
    for point in new_quantized:
        quantized_local.append(gp_Pnt(*map(float,point)).Transformed(inverse).Coord())
    quantized_local = np.array(quantized_local)
    export_cross = np.cross(quantized_local[1]-quantized_local[0],quantized_local[2]-quantized_local[0])
    dots = [float(c@normal/np.linalg.norm(c)) for c in [native_cross,export_cross]]
    if min(dots) <= 0: raise EdgePrecisionRejected('replacement_geometric_winding_reversed')
    maximum = 0.; trim_maximum=0.; classifier = BRepClass_FaceClassifier()
    samples=[(1/3,1/3,1/3),(1.,0.,0.),(0.,1.,0.),(0.,0.,1.),(.5,.5,0.),(.5,0.,.5),(0.,.5,.5)]
    for weights in samples:
        weights=np.asarray(weights); param=weights@uv; point=weights@new_local
        surface_point=np.array(surface.Value(float(param[0]),float(param[1])).Coord())
        maximum=max(maximum,float(np.linalg.norm(point-surface_point)))
        classifier.Perform(local_face,gp_Pnt2d(*map(float,param)),max(1e-7,BRep_Tool.Tolerance_s(local_face)))
        if classifier.State() not in (TopAbs_IN,TopAbs_ON):
            dist=BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float,point))).Vertex(),local_face)
            if not dist.IsDone(): raise EdgePrecisionRejected('trimmed_distance_failed')
            trim_maximum=max(trim_maximum,float(dist.Value()))
    if max(maximum,trim_maximum) > linear*1.0001+1e-7:
        raise EdgePrecisionRejected('replacement_exceeds_mesh_deflection')
    keep=[i for i in range(tri.NbNodes()) if i not in removed]
    kept_mapping={old_node:new for new,old_node in enumerate(keep,1)}
    mapping={i+1:kept_mapping.get(i) for i in range(tri.NbNodes())}
    triangles=np.concatenate([old[~mask],np.array([new_ring],dtype=np.int64)])
    remapped=np.array([[mapping[int(i)+1] for i in t] for t in triangles],dtype=np.int64)
    candidate=Poly_Triangulation(len(keep),len(remapped),tri.HasUVNodes(),tri.HasNormals())
    for new,old_node in enumerate(keep,1):
        candidate.SetNode(new,tri.Node(old_node+1))
        if tri.HasUVNodes(): candidate.SetUVNode(new,tri.UVNode(old_node+1))
        if tri.HasNormals(): candidate.SetNormal(new,tri.Normal(old_node+1))
    for i,t in enumerate(remapped,1): candidate.SetTriangle(i,Poly_Triangle(*map(int,t)))
    candidate.Deflection(tri.Deflection())
    candidate.SetMeshPurpose(tri.MeshPurpose())
    candidate.Parameters(tri.Parameters())
    before=len(_zero_indices(mesh['quantized'],old))
    after=len(_zero_indices(mesh['quantized'],triangles))
    if after > before: raise EdgePrecisionRejected('new_output_degeneracy')
    return candidate,mapping,dict(removed_node_indices=sorted(removed),old_patch_triangle_indices=np.flatnonzero(mask).tolist(),old_patch_triangles=patch.tolist(),new_patch_triangle=new_ring,piecewise_linear_hausdorff_bound_mm=bound,patch_map_nonnegative=True,sampled_mesh_to_cad_max_mm=maximum,sampled_trimmed_distance_max_mm=trim_maximum,native_geometric_cross_cad_normal_cosine=dots[0],output_geometric_cross_cad_normal_cosine=dots[1],before_zero=before,after_zero=after,before_triangles=len(old),after_triangles=len(triangles))


def repair_short_circular_edges(shape,linear,unit_scale=.001):
    """Coarsen only witnessed tiny circular edges; return explicit audit records."""
    if not math.isfinite(linear) or linear<=0 or not math.isfinite(unit_scale) or unit_scale<=0:
        raise ValueError('positive finite deflection and unit scale required')
    faces=[TopoDS.Face_s(x) for x in _subshapes(shape,TopAbs_FACE)]
    meshes={}; candidates=[]; records=[]
    for fi,face in enumerate(faces):
        try: mesh=_mesh(face,unit_scale)
        except EdgePrecisionRejected: continue
        meshes[fi]=mesh
        zeros=_zero_indices(mesh['quantized'],mesh['triangles'])
        native=set(_zero_indices(mesh['world'],mesh['triangles']).tolist())
        witnesses=[int(i) for i in zeros if int(i) not in native]
        if not witnesses: continue
        witness_nodes=set(mesh['triangles'][witnesses].flatten())
        for raw in _subshapes(face,TopAbs_EDGE):
            edge=TopoDS.Edge_s(raw)
            if any(edge.IsSame(x) for x in candidates): continue
            if BRep_Tool.Degenerated_s(edge): continue
            curve=BRepAdaptor_Curve(edge)
            if curve.GetType()!=GeomAbs_Circle or curve.LastParameter()-curve.FirstParameter() > 1e-3: continue
            p=BRep_Tool.PolygonOnTriangulation_s(edge,mesh['tri'],mesh['loc'])
            if p is not None and len(set(p.Node(i)-1 for i in range(1,p.NbNodes()+1))&witness_nodes)>=2:
                candidates.append(edge)
    before_total=sum(len(_zero_indices(m['quantized'],m['triangles'])) for m in meshes.values())
    for edge_index,edge in enumerate(candidates):
        record=dict(edge_candidate=edge_index,method='synchronized_short_circle_disk_retriangulation',accepted=False)
        records.append(record)
        try:
            owners=[i for i,f in enumerate(faces) if any(edge.IsSame(raw) for raw in _subshapes(f,TopAbs_EDGE))]
            record['owner_face_indices']=owners
            if len(owners)!=2: raise EdgePrecisionRejected('requires_two_distinct_owner_faces')
            if any(faces[fi].IsPartner(other) for fi in owners for j,other in enumerate(faces) if fi!=j):
                raise EdgePrecisionRejected('owner_face_has_unscoped_shared_tshape_partner')
            curve=BRepAdaptor_Curve(edge);first,last=curve.FirstParameter(),curve.LastParameter();radius=curve.Circle().Radius()
            tolerance=BRep_Tool.Tolerance_s(edge)
            bound=2*radius*math.sin((last-first)/4)**2
            record.update(arc_length_mm=radius*(last-first),circular_chord_bound_mm=bound,source_edge_tolerance_mm=tolerance,source_parameter_range=[first,last])
            if not 0<last-first<1e-3 or not math.isfinite(bound) or bound>min(tolerance,linear*.01):
                raise EdgePrecisionRejected('circular_chord_exceeds_source_tolerance')
            updates=[];maps=[];owner_records=[];endpoint_positions=[];parameter_sets=[]
            for fi in owners:
                mesh=_mesh(faces[fi],unit_scale)
                p,nodes,parameters=_polygon(edge,mesh)
                if max(abs(parameters[0]-first),abs(parameters[-1]-last))>1e-12:
                    raise EdgePrecisionRejected('polygon_does_not_retain_full_cad_edge')
                endpoint_positions.append(mesh['world'][[nodes[0],nodes[-1]]]);parameter_sets.append(parameters)
                endpoint_curve_error=max(np.linalg.norm(mesh['world'][node]-np.array(curve.Value(param).Coord())) for node,param in zip([nodes[0],nodes[-1]],[first,last]))
                if endpoint_curve_error+bound>tolerance:
                    raise EdgePrecisionRejected('endpoint_error_exceeds_source_tolerance')
                candidate,mapping,detail=_build_candidate(edge,mesh,nodes,parameters,tolerance,linear,unit_scale)
                detail.update(face_index=fi,endpoint_curve_error_mm=float(endpoint_curve_error),original_polygon_nodes=nodes,original_polygon_parameters=parameters)
                updates.append((faces[fi],mesh['tri'],candidate,mesh['loc']));maps.append(mapping);owner_records.append(detail)
            if not np.array_equal(endpoint_positions[0],endpoint_positions[1]):
                raise EdgePrecisionRejected('shared_endpoints_not_identical')
            if not np.array_equal(parameter_sets[0],parameter_sets[1]):
                raise EdgePrecisionRejected('shared_polygon_sampling_not_identical')
            if sum(x['after_zero'] for x in owner_records)>=sum(x['before_zero'] for x in owner_records):
                raise EdgePrecisionRejected('no_output_degeneracy_improvement')
            record['owners']=owner_records
            def validate():
                endpoint=[]
                for fi in owners:
                    mesh=_mesh(faces[fi],unit_scale)
                    p=BRep_Tool.PolygonOnTriangulation_s(edge,mesh['tri'],mesh['loc'])
                    if p is None or p.NbNodes()!=2 or not p.HasParameters(): return False
                    if p.Parameter(1)!=first or p.Parameter(2)!=last: return False
                    endpoint.append(mesh['world'][[p.Node(1)-1,p.Node(2)-1]])
                return np.array_equal(endpoint[0],endpoint[1]) and np.array_equal(endpoint[0],endpoint_positions[0])
            result=replace_triangulations(updates,node_maps=maps,validate=validate)
            record['transaction']=result
            if not result['accepted']:
                record['reason']='triangulation_transaction_rejected: '+result.get('reason','unknown')
                continue
            record.update(accepted=True,reason='two_owner_disk_retriangulation_with_preserved_cad_endpoints',removed_boundary_samples=4,removed_triangles=4)
        except EdgePrecisionRejected as exc:
            record['reason']=str(exc)
    after_total=0
    for fi in meshes:
        mesh=_mesh(faces[fi],unit_scale);after_total+=len(_zero_indices(mesh['quantized'],mesh['triangles']))
    return dict(accepted_edges=sum(r['accepted'] for r in records),rejected_edges=sum(not r['accepted'] for r in records),before_zero=before_total,after_zero=after_total,records=records,limitation='Only witnessed four-sample short circular edges with a three-triangle disk on both owners are supported; sampled CAD checks are not a global geometric certificate. Existing source CAD invalidity is unchanged.')

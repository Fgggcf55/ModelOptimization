"""Local mesh conformity along repaired faces' shared CAD edges.

Boundary sampling is the union of existing CAD curve parameters. Only incident
triangles are refined. Separate face vertices/normals retain hard creases. No
unrelated meshes, global point welding, or simplification is performed.
"""
import math
import time
import numpy as np
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve, GeomAPI_ProjectPointOnSurf
from OCP.Geom import Geom_ConicalSurface
from OCP.ElSLib import ElSLib
from OCP.GeomLProp import GeomLProp_SLProps
from OCP.Poly import Poly_Triangulation, Poly_Triangle
from OCP.TopAbs import TopAbs_FORWARD, TopAbs_EDGE
from OCP.TopExp import TopExp_Explorer, TopExp
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt
from .repair import verify_surface, _is_cone_pole, _is_cone_pole_point


def edges(shape):
    result=[];iterator=TopExp_Explorer(shape,TopAbs_EDGE)
    while iterator.More():
        edge=TopoDS.Edge_s(iterator.Current())
        if not any(edge.IsSame(old) for old in result):result.append(edge)
        iterator.Next()
    return result


def triangulation(face):
    location=TopLoc_Location()
    return BRep_Tool.Triangulation_s(face,location),location


class ConformityError(ValueError):
    pass


def read_mesh(face):
    tri, loc = triangulation(face)
    if tri is None or not tri.NbTriangles():
        raise ConformityError('Missing triangulation')
    world = np.array([tri.Node(i).Transformed(loc.Transformation()).Coord() for i in range(1, tri.NbNodes()+1)])
    indices = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles()+1)], dtype=np.int64)-1
    # This temporary grouping only detects physical boundaries; candidate
    # vertex IDs remain distinct and no attributes are merged.
    _, ids = np.unique(np.rint(world/1e-8).astype(np.int64), axis=0, return_inverse=True)
    counts, raw = {}, {}
    for triangle in indices:
        for a,b in ((0,1),(1,2),(2,0)):
            i,j = int(triangle[a]), int(triangle[b])
            key = tuple(sorted((int(ids[i]),int(ids[j]))))
            counts[key] = counts.get(key,0)+1
            raw[key] = (i,j)
    boundary = [raw[key] for key,count in counts.items() if count==1]
    return dict(face=face, tri=tri, loc=loc, vertices=list(world), indices=indices,
                boundary=boundary, chains={}, changed_nodes=set())


class EdgeParameters:
    def __init__(self, edge):
        self.edge = edge
        self.curve = BRep_Tool.Curve_s(edge,0.,0.)
        adaptor = BRepAdaptor_Curve(edge)
        self.first, self.last = adaptor.FirstParameter(), adaptor.LastParameter()
        self.span = self.last-self.first
        self.tolerance = max(1e-6,10*BRep_Tool.Tolerance_s(edge))
        self.param_epsilon = max(1e-12, self.span*1e-10)
        self.closed = (adaptor.Value(self.first).Distance(adaptor.Value(self.last)) <= self.tolerance)
        if self.curve is None or not math.isfinite(self.span) or self.span <= 0:
            raise ConformityError('Unusable shared CAD edge')
        forward=TopoDS.Edge_s(edge.Oriented(TopAbs_FORWARD))
        first=TopExp.FirstVertex_s(forward);last=TopExp.LastVertex_s(forward)
        if first.IsNull() or last.IsNull():
            raise ConformityError('Missing CAD edge endpoint vertex')
        self.anchors=[(self.first,np.array(BRep_Tool.Pnt_s(first).Coord())),
                      (self.last,np.array(BRep_Tool.Pnt_s(last).Coord()))]
        self.vertex_tolerances=[BRep_Tool.Tolerance_s(first),BRep_Tool.Tolerance_s(last)]
        scale=max(1.,*(abs(float(v)) for _,point in self.anchors for v in point))
        self.anchor_epsilon=256*math.ulp(scale)

    def anchor(self,point):
        # Shared CAD vertices, not independent curve endpoints, define junctions.
        # Coordinate identification is limited to floating-point roundoff; the
        # CAD tolerance is recorded as evidence and never used to weld features.
        matches=[parameter for parameter,coords in self.anchors
                 if np.linalg.norm(np.asarray(point)-coords)<=self.anchor_epsilon]
        if not matches:return None
        if len(matches)>1 and not self.closed:
            raise ConformityError('Distinct CAD endpoints indistinguishable at numerical roundoff')
        return matches[0]

    def distance(self,coords):
        point=gp_Pnt(*[float(x) for x in coords])
        projection=GeomAPI_ProjectPointOnCurve(point,self.curve,self.first,self.last)
        distance=min(point.Distance(self.curve.Value(t)) for t in (self.first,self.last))
        return min(distance,projection.LowerDistance()) if projection.NbPoints() else distance

    def project(self, coords):
        anchor=self.anchor(coords)
        if anchor is not None:return self.first if self.closed and anchor==self.last else anchor
        point = gp_Pnt(*[float(x) for x in coords])
        projection = GeomAPI_ProjectPointOnCurve(point, self.curve, self.first, self.last)
        choices = [(point.Distance(self.curve.Value(t)),t) for t in (self.first,self.last)]
        if projection.NbPoints():
            choices.append((projection.LowerDistance(),projection.LowerDistanceParameter()))
        distance, parameter = min(choices)
        if distance > self.tolerance:
            return None
        if self.closed and abs(parameter-self.last) <= self.param_epsilon:
            parameter=self.first
        return float(parameter)

    def point(self, parameter):
        for value,coords in self.anchors:
            if abs(parameter-value)<=self.param_epsilon:return coords.copy()
        if self.closed:
            parameter = self.first+(parameter-self.first)%self.span
        return np.array(self.curve.Value(float(parameter)).Coord())

    def delta(self, a, b):
        delta=b-a
        if self.closed:
            delta=(delta+self.span/2)%self.span-self.span/2
        return delta

    def canonical(self, parameters):
        result=[]
        for parameter in sorted(parameters):
            if not result or parameter-result[-1] > self.param_epsilon:
                result.append(parameter)
        if self.closed and len(result)>1 and self.span-result[-1]+result[0] <= self.param_epsilon:
            result.pop()
        return result

    def nearest(self, parameter, canonical):
        index=min(range(len(canonical)),key=lambda i:abs(self.delta(parameter,canonical[i])))
        if abs(self.delta(parameter,canonical[index])) > self.param_epsilon*1.01:
            raise ConformityError('Parameter union lost an endpoint')
        return index


def refine_triangle(triangle, chains, vertices):
    splits=[]
    for k in range(3):
        a,b=int(triangle[k]),int(triangle[(k+1)%3])
        chain=chains.get((a,b))
        if chain is None:
            reverse=chains.get((b,a))
            chain=list(reversed(reverse)) if reverse is not None else [a,b]
        splits.append(chain)
    changed=[i for i,chain in enumerate(splits) if len(chain)>2]
    if not changed:
        return [list(triangle)]
    if len(changed)==1:
        k=changed[0];chain=splits[k];opposite=int(triangle[(k+2)%3])
        return [[a,b,opposite] for a,b in zip(chain[:-1],chain[1:])]
    # A common triangle touching two CAD boundaries is triangulated through
    # an interior witness. Winding and trimmed-face checks reject foldovers.
    ring=[node for chain in splits for node in chain[:-1]]
    centre=len(vertices)
    vertices.append(np.mean([vertices[int(i)] for i in triangle],axis=0))
    return [[a,b,centre] for a,b in zip(ring,ring[1:]+ring[:1])]


def build_candidate(mesh):
    vertices=mesh['vertices']
    triangles=[]
    for triangle in mesh['indices']:
        triangles.extend(refine_triangle(triangle,mesh['chains'],vertices))
    candidate=Poly_Triangulation(len(vertices),len(triangles),False,True)
    face=mesh['face'];inverse=mesh['loc'].Transformation().Inverted()
    local=TopoDS.Face_s(face.Located(TopLoc_Location()).Oriented(TopAbs_FORWARD))
    surface=BRep_Tool.Surface_s(local)
    original=mesh['tri']
    for i,coords in enumerate(vertices,1):
        point=gp_Pnt(*[float(x) for x in coords]).Transformed(inverse)
        candidate.SetNode(i,point)
        projection=GeomAPI_ProjectPointOnSurf(point,surface)
        if not projection.NbPoints():raise ConformityError('Cannot compute per-face normal')
        u,v=projection.LowerDistanceParameters()
        pole=_is_cone_pole_point(surface,point)
        if isinstance(surface,Geom_ConicalSurface) and not pole:
            # Generic projection can snap a true near-pole point onto the apex.
            # Analytic parameters retain its azimuth and regular surface normal.
            u,v=ElSLib.Parameters_s(surface.Cone(),point)
        # A cone's exact mathematical pole has no unique normal. The analytic
        # fan keeps one pole vertex per sector with its limiting surface normal.
        # Preserve that split only for an unchanged original pole; finite CAD
        # tolerances must never turn nearby, regular surface points into poles.
        if (i<=original.NbNodes() and original.HasNormals() and
                i-1 not in mesh['changed_nodes'] and pole and _is_cone_pole(surface,(u,v))):
            original_world=original.Node(i).Transformed(mesh['loc'].Transformation())
            normal=original.Normal(i);values=np.array(normal.Coord())
            if (np.array_equal(np.asarray(coords),np.array(original_world.Coord())) and
                    np.isfinite(values).all() and np.linalg.norm(values)>1e-12):
                candidate.SetNormal(i,normal)
                continue
        props=GeomLProp_SLProps(surface,u,v,1,1e-9)
        if props.IsNormalDefined():candidate.SetNormal(i,props.Normal())
        elif i<=original.NbNodes() and original.HasNormals():candidate.SetNormal(i,original.Normal(i))
        else:raise ConformityError('Undefined surface normal at inserted node')
    for i,triangle in enumerate(triangles,1):
        candidate.SetTriangle(i,Poly_Triangle(*[int(x)+1 for x in triangle]))
    candidate.Deflection(original.Deflection())
    return candidate


def _boundary_ownership(mesh):
    original=mesh['tri'];location=mesh['loc']
    points=np.array([original.Node(i).Transformed(location.Transformation()).Coord() for i in range(1,original.NbNodes()+1)])
    boundary={tuple(sorted(segment)):segment for segment in mesh['boundary']}
    cad_edges=[e for e in edges(mesh['face']) if not BRep_Tool.Degenerated_s(e) and not BRep_Tool.IsClosed_s(e,mesh['face'])]
    params=[EdgeParameters(edge) for edge in cad_edges]
    assigned={};method={};scores={}
    # Native edge polygons establish actual topological ownership, independently
    # of broad tolerances or nearby trim curves.
    for index,edge in enumerate(cad_edges):
        polygon=BRep_Tool.PolygonOnTriangulation_s(edge,original,location)
        if polygon is None:continue
        ids=[polygon.Node(i)-1 for i in range(1,polygon.NbNodes()+1)]
        for a,b in zip(ids[:-1],ids[1:]):
            key=tuple(sorted((a,b)))
            if key not in boundary:raise ConformityError('Native edge polygon is not a mesh boundary')
            if key in assigned and assigned[key]!=index:raise ConformityError('Native edge polygon ownership conflicts')
            assigned[key]=index;method[key]='native_polygon'
    for key,(a,b) in boundary.items():
        if key in assigned:continue
        candidates=[]
        for index,p in enumerate(params):
            if p.project(points[a]) is None or p.project(points[b]) is None:continue
            interior=[points[v] for v in (a,b) if p.anchor(points[v]) is None]
            # An exact pair of CAD endpoints is also a topological witness;
            # duplicate edges with that same pair remain ambiguous and reject.
            score=max((params[index].distance(point) for point in interior),default=0.)
            candidates.append((score,index,len(interior) if interior else 2))
        if not candidates:continue
        candidates.sort();best,index,witnesses=candidates[0]
        if len(candidates)>1:
            scale=max(1.,float(np.abs(points[[a,b]]).max()));epsilon=max(1e-12,256*math.ulp(scale))
            if not witnesses or best>epsilon or candidates[1][0]<=max(epsilon,best*8):
                raise ConformityError('Ambiguous boundary ownership lacks a unique precise witness')
        assigned[key]=index;method[key]='unique_curve_or_endpoint_witness';scores[key]=[list(x) for x in candidates]
    return cad_edges,params,assigned,method,scores,points


def _segments_for_cad_edge(mesh,edge,params):
    polygon=BRep_Tool.PolygonOnTriangulation_s(edge,mesh['tri'],mesh['loc'])
    if polygon is not None:
        ids=[polygon.Node(i)-1 for i in range(1,polygon.NbNodes()+1)]
        keys={tuple(sorted((a,b))) for a,b in zip(ids[:-1],ids[1:])}
        segments=[(a,b) for a,b in mesh['boundary'] if tuple(sorted((a,b))) in keys]
        if len(segments)!=len(keys):raise ConformityError('Native selected edge polygon is not a complete mesh boundary')
        used={v:params.project(mesh['tri'].Node(v+1).Transformed(mesh['loc'].Transformation()).Coord()) for pair in segments for v in pair}
        if any(value is None for value in used.values()):raise ConformityError('Native selected edge polygon cannot be parameterized')
        return segments,used,'native_polygon'
    if '_edge_ownership' not in mesh:mesh['_edge_ownership']= _boundary_ownership(mesh)
    cad_edges,all_params,assigned,method,scores,points=mesh['_edge_ownership']
    target=next(i for i,e in enumerate(cad_edges) if e.IsSame(edge))
    segments=[(a,b) for a,b in mesh['boundary'] if assigned.get(tuple(sorted((a,b))))==target]
    used={vertex:params.project(points[vertex]) for segment in segments for vertex in segment}
    if not segments or any(value is None for value in used.values()):raise ConformityError('No complete assigned CAD-edge boundary')
    return segments,used,'unique_curve_or_endpoint_witness'


def prepare_conformity(part_faces, repaired_indices, linear=.1):
    """Return accepted candidates + full diagnostics without changing any face."""
    started=time.perf_counter();meshes={};edge_rows=[];skipped=[]
    selected_edges=[]
    for index in repaired_indices:
        for edge in edges(part_faces[index]):
            if BRep_Tool.Degenerated_s(edge) or BRep_Tool.IsClosed_s(edge,part_faces[index]):continue
            if not any(edge.IsSame(old) for old in selected_edges):selected_edges.append(edge)
    for edge in selected_edges:
        incident=[i for i,face in enumerate(part_faces) if any(edge.IsSame(other) for other in edges(face))]
        if len(incident)!=2:
            skipped.append({'incident_faces':incident,'reason':'source_open_edge' if len(incident)<2 else 'source_nonmanifold_edge'})
            continue
        params=EdgeParameters(edge);associations={};all_params=[];assignment_modes={}
        for index in incident:
            if index not in meshes:meshes[index]=read_mesh(part_faces[index])
            mesh=meshes[index];segments,used,mode=_segments_for_cad_edge(mesh,edge,params)
            assignment_modes[str(index)]=mode
            associations[index]=(segments,used);all_params.extend(used.values())
        canonical=params.canonical(all_params if params.closed else all_params+[params.first,params.last])
        coverage={}
        row={'incident_faces':incident,'original_segments':{str(i):len(associations[i][0]) for i in incident},
             'canonical_samples':len(canonical),'closed_cad_edge':params.closed,'inserted_nodes':{},
             'assignment_modes':assignment_modes,'source_edge_tolerance_mm':BRep_Tool.Tolerance_s(edge),
             'source_vertex_tolerances_mm':params.vertex_tolerances,
             'endpoint_anchor_discrepancies_mm':[float(np.linalg.norm(point-params.curve.Value(t).Coord())) for t,point in params.anchors],
             'endpoint_anchor_identification_roundoff_mm':params.anchor_epsilon}
        for index in incident:
            mesh=meshes[index];segments,used=associations[index];node_for_parameter={}
            for node,parameter in used.items():
                c=params.nearest(parameter,canonical);node_for_parameter.setdefault(c,node)
                mesh['vertices'][node]=params.point(canonical[c]);mesh['changed_nodes'].add(node)
            added=0;covered=[]
            for a,b in segments:
                pa=canonical[params.nearest(used[a],canonical)]
                pb=canonical[params.nearest(used[b],canonical)]
                delta=params.delta(pa,pb)
                if abs(delta)<=params.param_epsilon:raise ConformityError('Zero-length boundary parameter interval')
                if params.closed and abs(abs(delta)-params.span/2)<=params.param_epsilon:
                    raise ConformityError('Ambiguous half-period boundary segment')
                interior=[]
                for c,parameter in enumerate(canonical):
                    fraction=params.delta(pa,parameter)/delta
                    if params.param_epsilon/abs(delta)<fraction<1-params.param_epsilon/abs(delta):
                        interior.append((fraction,c))
                ordered=sorted(interior)
                param_chain=[params.nearest(used[a],canonical)]+[c for _,c in ordered]+[params.nearest(used[b],canonical)]
                covered.extend(tuple(sorted((x,y))) for x,y in zip(param_chain[:-1],param_chain[1:]))
                chain=[a]
                for _,c in ordered:
                    if c not in node_for_parameter:
                        node_for_parameter[c]=len(mesh['vertices']);mesh['vertices'].append(params.point(canonical[c]));added+=1
                    chain.append(node_for_parameter[c])
                chain.append(b)
                if (a,b) in mesh['chains'] or (b,a) in mesh['chains']:
                    raise ConformityError('Ambiguous CAD-edge assignment for mesh boundary')
                mesh['chains'][(a,b)]=chain
            row['inserted_nodes'][str(index)]=added
            coverage[index]=sorted(covered)
        expected=[(i,i+1) for i in range(len(canonical)-1)]
        if params.closed:expected.append((0,len(canonical)-1))
        if any(segments!=sorted(expected) for segments in coverage.values()):
            raise ConformityError('Incomplete or ambiguous shared CAD-edge coverage')
        row['identical_complete_edge_segments']=True
        edge_rows.append(row)
    candidates=[];checks=[];failed=[]
    for index,mesh in sorted(meshes.items()):
        candidate=build_candidate(mesh);detail={'face_index':index}
        checked=verify_surface(part_faces[index],candidate,linear,detail)
        row={'face_index':index,'old_nodes':mesh['tri'].NbNodes(),'new_nodes':candidate.NbNodes(),
             'old_triangles':mesh['tri'].NbTriangles(),'new_triangles':candidate.NbTriangles(),
             'max_checked_error_mm':checked}
        if checked is None:failed.append(detail)
        checks.append(row);candidates.append((index,part_faces[index],candidate))
    return candidates,dict(method='shared_cad_edge_parameter_union_and_local_refinement',accepted=not failed,
                           edges=edge_rows,skipped_edges=skipped,checks=checks,failed_faces=failed,elapsed_seconds=time.perf_counter()-started,
                           applied=False,limitation='Finite trimmed-face and coverage samples; not a certified global Hausdorff bound. Per-face vertices and normals remain independent.')



def conform_repaired_edges(part_faces, repaired_indices, linear=.1):
    """Validate every candidate then apply as one operation; failures are reported.

    Open/nonmanifold source edges are explicitly skipped. A rejection leaves all
    original triangulations untouched; it must not abort conversion of the part.
    """
    started=time.perf_counter()
    if not repaired_indices:
        return {'method':'shared_cad_edge_parameter_union_and_local_refinement',
                'accepted':True,'applied':False,'checks':[],'edges':[],
                'skipped_edges':[],'failed_faces':[],'elapsed_seconds':0.}
    try:
        candidates,quality=prepare_conformity(part_faces,repaired_indices,linear)
    except Exception as exc:
        return {'method':'shared_cad_edge_parameter_union_and_local_refinement',
                'accepted':False,'applied':False,'reason':str(exc),
                'error_type':type(exc).__name__,'elapsed_seconds':time.perf_counter()-started}
    if not quality['accepted']:
        return quality
    original=[(face,triangulation(face)[0]) for _,face,_ in candidates]
    builder=BRep_Builder()
    try:
        for _,face,tri in candidates:builder.UpdateFace(face,tri,True)
    except Exception as exc:
        for face,tri in original:builder.UpdateFace(face,tri,True)
        quality.update(accepted=False,applied=False,reason='Candidate attachment rolled back: '+str(exc))
        return quality
    quality['applied']=bool(candidates)
    quality['elapsed_seconds']=time.perf_counter()-started
    return quality

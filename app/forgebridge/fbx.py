"""Static binary FBX 7.4 writer. Geometry, normals, color and assembly hierarchy."""
from collections import Counter
import math
import struct
import zlib
from pathlib import Path
import numpy as np
from . import PRODUCT_NAME
from .topology import MODES, polygon_buffers

# Keep opt-in topology expansion bounded across an assembly, in addition to
# the topology builder's per-primitive limit. Tests may lower this guard.
_MAX_EXPORT_POLYGONS=6_000_000

def prop(value):
    if isinstance(value, np.ndarray):
        a = np.ascontiguousarray(value).ravel()
        if a.dtype.kind == 'f': tag=b'd'; a=a.astype('<f8')
        else: tag=b'i'; a=a.astype('<i4')
        raw=a.tobytes(); packed=zlib.compress(raw,6)
        return tag+struct.pack('<III',len(a),1,len(packed))+packed
    if isinstance(value,np.int32): return b'I'+struct.pack('<i',int(value))
    if isinstance(value,bool): return b'C'+bytes([value])
    if isinstance(value,int): return b'L'+struct.pack('<q',value)
    if isinstance(value,float): return b'D'+struct.pack('<d',value)
    if isinstance(value,bytes): return b'R'+struct.pack('<I',len(value))+value
    raw=str(value).encode('utf-8'); return b'S'+struct.pack('<I',len(raw))+raw

def node(name,values=(),children=()): return (name,list(values),list(children))
def encode(n, offset):
    name,values,children=n; name=name.encode('ascii'); props=b''.join(map(prop,values))
    start=offset+13+len(name)+len(props)
    chunks=[]
    for child in children:
        b=encode(child,start);chunks.append(b);start+=len(b)
    if children: chunks.append(b'\0'*13);start+=13
    if start>=2**32: raise ValueError('FBX 7.4 文件超过 4 GiB，请分部件导出或使用 GLB。')
    return struct.pack('<IIIB',start,len(values),len(props),len(name))+name+props+b''.join(chunks)

def p(name,typ,*values): return node('P',[name,typ,{'int':'Integer','double':'Number'}.get(typ,''),'A',*values])
def properties(children): return node('Properties70',children=children)
def transform(matrix):
    t=matrix[:3,3]; r=matrix[:3,:3].copy(); s=np.linalg.norm(r,axis=0)
    if np.any(s<1e-15): raise ValueError('FBX 不支持零缩放节点。')
    r/=s
    if np.linalg.det(r)<0: s[0]*=-1;r[:,0]*=-1
    if not np.allclose(r.T@r,np.eye(3),atol=1e-6): raise ValueError('FBX 节点含剪切变换，请使用 GLB。')
    y=math.asin(float(np.clip(-r[2,0],-1,1)))
    if abs(math.cos(y))>1e-7: x=math.atan2(r[2,1],r[2,2]);z=math.atan2(r[1,0],r[0,0])
    else: x=math.atan2(-r[1,2],r[1,1]);z=0
    return t,np.degrees([x,y,z]),s

class ObjectSink:
    """Write one mesh at a time; never retain a full assembly's FBX arrays."""
    def __init__(self,out):
        self.out=out;self.start=out.tell();out.write(struct.pack('<IIIB',0,0,0,7)+b'Objects')
    def append(self,item):self.out.write(encode(item,self.out.tell()))
    def finish(self):
        self.out.write(b'\0'*13);end=self.out.tell()
        if end>=2**32:raise ValueError('FBX 7.4 文件超过 4 GiB，请使用分部件导出。')
        self.out.seek(self.start);self.out.write(struct.pack('<IIIB',end,0,0,7));self.out.seek(end)

def _newell_and_reference(pos, tri):
    v=np.asarray(pos,dtype=np.float32)[tri]
    newell=np.zeros((len(tri),3),dtype=np.float32)
    prev=v[:,-1]
    for k in range(tri.shape[1]):
        curr=v[:,k]
        newell[:,0]+=(prev[:,1]-curr[:,1])*(prev[:,2]+curr[:,2])
        newell[:,1]+=(prev[:,2]-curr[:,2])*(prev[:,0]+curr[:,0])
        newell[:,2]+=(prev[:,0]-curr[:,0])*(prev[:,1]+curr[:,1])
        prev=curr
    stable=np.cross(pos[tri[:,1]]-pos[tri[:,0]],pos[tri[:,2]]-pos[tri[:,0]])
    # Four-corner polygons use their complete area vector. The first triangle
    # expression above stays identical for the default three-corner path.
    for k in range(3,tri.shape[1]):
        stable+=np.cross(pos[tri[:,k-1]]-pos[tri[:,0]],pos[tri[:,k]]-pos[tri[:,0]])
    reference_squared=np.sum(stable*stable,axis=1)
    newell_squared=np.sum(newell*newell,axis=1,dtype=np.float32)
    supported=reference_squared>1e-35
    invalid=supported & (newell_squared<=1e-35)
    norm=np.linalg.norm(newell.astype(float),axis=1);refnorm=np.sqrt(reference_squared)
    dot=np.einsum('ij,ij->i',newell.astype(float),stable)/np.maximum(norm*refnorm,1e-300)
    angles=np.degrees(np.arccos(np.clip(dot,-1,1)))
    angles[~supported]=0
    angles[invalid]=180
    return stable,invalid,angles


def _prepare_geometry_origin(pos,tri,*,quads=None,ngons=()):
    """Return (encoded_positions, mesh_child_translation, evidence).

    The caller keeps the source Null frame unchanged and puts the returned
    translation on the existing technical Mesh child, shared per primitive.
    A rejected candidate returns the original array and zero translation.
    """
    pos=np.asarray(pos,dtype=float);tri=np.asarray(tri,dtype=np.int64)
    def references(positions):
        result=_newell_and_reference(positions,tri)
        other = ([quads] if quads is not None and len(quads) else []) + list(ngons)
        if not other:return result
        batches = [result] + [_newell_and_reference(positions, faces) for faces in other]
        return tuple(np.concatenate(axis, axis=0) for axis in zip(*batches))
    offset=np.zeros(3)
    evidence={'applied':False,'newell_invalid_before':0,'newell_invalid_after':None,'reason':'no diagnosed cancellation'}
    if not len(tri):return pos,offset,evidence
    reference,before,angles_before=references(pos)
    evidence['newell_invalid_before']=int(before.sum())
    if not before.any():return pos,offset,evidence
    origin=np.asarray((pos.min(0)+pos.max(0))*.5,dtype=np.float32).astype(float)
    shifted=pos-origin
    exact=np.array_equal(shifted.astype(np.float32).astype(float),shifted)
    restored=shifted+origin
    if not exact or not np.array_equal(restored,pos):
        evidence['reason']='candidate would add float32 coordinate quantization';return pos,offset,evidence
    reference_after,after,angles_after=references(shifted)
    evidence.update(newell_invalid_after=int(after.sum()),max_newell_angle_before_deg=float(angles_before.max()),max_newell_angle_after_deg=float(angles_after.max()))
    # Preserve all exact cross products, and do not replace a numerical failure
    # with a different face failure. The 0.2-degree guard is the existing actual
    # consumer-normal threshold, not a relaxation of round-trip acceptance.
    if not np.array_equal(reference_after,reference):
        evidence['reason']='cross products would change';return pos,offset,evidence
    if after.any() or np.any(angles_after>np.maximum(angles_before,.2)+1e-9):
        evidence['reason']='candidate does not remove cancellation without new angular failures';return pos,offset,evidence
    evidence.update(applied=True,reason='exact local-origin shift removes diagnosed float32 Newell cancellation',origin_m=origin.tolist(),float32_coordinates_exact=True,restoration_exact=True,cross_products_exact=True)
    return shifted,origin,evidence


def _polygon_arrays(pos, polygons, normals, corner_rasters=None):
    """Write outline corners. Keep the filled triangulation for precision checks."""
    corners, offsets, raster = polygon_buffers(polygons, pos, corner_rasters)
    sizes = np.diff(offsets)
    triangles = corners[raster]
    quads = corners[offsets[:-1][sizes == 4, None] + np.arange(4)]
    indices = corners.astype(np.int32)
    indices[offsets[1:]-1] = -indices[offsets[1:]-1]-1
    if normals is not None:
        direct_normals = normals[corners]
    elif len(sizes):
        points = pos[triangles]
        vectors = np.cross(points[:, 1]-points[:, 0], points[:, 2]-points[:, 0])
        face_normals = np.add.reduceat(vectors, np.r_[0, np.cumsum(sizes-2)[:-1]], axis=0)
        face_normals /= np.maximum(np.linalg.norm(face_normals, axis=1, keepdims=True), 1e-300)
        direct_normals = np.repeat(face_normals, sizes, axis=0)
    else:
        direct_normals = np.empty((0, 3))
    return indices, direct_normals, triangles, quads



def _weld_cad_controls(pos, indices, pairs):
    pairs=np.asarray(pairs,dtype=np.int64).reshape(-1,2)
    if (pairs.ndim!=2 or pairs.shape[1]!=2 or np.any(pairs<0) or np.any(pairs>=len(pos))
            or not np.array_equal(pos[pairs[:,0]],pos[pairs[:,1]])):
        raise ValueError('CAD 共享边的控制点与输出几何不一致。')
    ids=np.arange(len(pos)); ids[pairs[:,0]]=pairs[:,1]
    ends=indices<0
    keep,corners=np.unique(ids[np.where(ends,~indices,indices)],return_inverse=True)
    return pos[keep],np.where(ends,~corners,corners).astype(np.int32)

def _ngon_groups(polygons):
    """Group full 5+-corner outlines by arity for the consumer normal check."""
    from .topology import IndexRows
    if not isinstance(polygons, IndexRows):
        return ()
    sizes = np.diff(polygons.offsets)
    return tuple(polygons.indices[polygons.offsets[:-1][sizes == n, None]+np.arange(n)]
                 for n in np.unique(sizes[sizes > 4]))


def _check_polygon_budget(scene,mode,mesh_modes=None):
    """Reject an unsafe assembly-wide expansion before touching output files."""
    if not mesh_modes and mode in ('triangles', 'ngons'):return
    estimate=0;seen=set()
    for i,_,_ in scene.walk():
        if 'mesh' not in scene.nodes[i]:continue
        mesh=scene.nodes[i]['mesh']
        if mesh in seen:continue
        seen.add(mesh)
        layout = (mesh_modes or {}).get(mesh, mode)
        if layout in ('triangles', 'ngons'):continue
        source_triangles = 0
        definitions=scene.data['meshes'][mesh]['primitives']
        accessors=scene.data.get('accessors')
        if accessors is not None:
            for primitive in definitions:
                if primitive.get('mode',4)!=4:continue
                accessor=primitive.get('indices',primitive['attributes']['POSITION'])
                source_triangles+=int(accessors[accessor]['count'])//3
        else:
            source_triangles+=sum(len(tri) for _,tri,_,_ in scene.primitives(i))
        estimate+=source_triangles*(3 if layout=='quads' else 1)
        if estimate>_MAX_EXPORT_POLYGONS:
            raise ValueError(f'FBX 网格模式预计产生最多 {estimate:,} 个多边形，超过装配保护上限 {_MAX_EXPORT_POLYGONS:,}；请分部件导出或选择三角面。')


def _validate_polygon_float32(pos,triangles,quads,*,source_mesh,primitive,ngons=()):
    """Fail closed when a new layout cannot survive float32 consumers.

    FBX positions are doubles, but Blender stores mesh coordinates as float32.
    Check the FINAL encoded coordinates after the exact-origin guard. This
    validates winding/area, not a geometric-error bound or a CAD comparison.
    No vertices are moved, merged, deleted, or approximately recentered here.
    """
    def fail(kind,index,reason):
        raise ValueError(f'FBX float32 精度检查失败（mesh {source_mesh}, primitive {primitive}, '
                         f'{kind} {index}）：{reason}；未移动或删除网格，请使用三角面模式或在 CAD 中调整坐标原点后重试。')

    with np.errstate(over='ignore',invalid='ignore',under='ignore'):
        rounded=np.asarray(pos,dtype=np.float32)
    bad=~np.isfinite(rounded).all(axis=1)
    if bad.any():fail('vertex',int(np.flatnonzero(bad)[0]),'坐标无法表示为有限 float32')

    def directions(points):
        # Normalize edge scale before cross products to avoid diagnosing an
        # otherwise valid tiny/large double-precision polygon via underflow.
        with np.errstate(over='ignore',invalid='ignore',divide='ignore'):
            delta=points-points[:,0,None,:]
            scale=np.max(np.abs(delta),axis=(1,2))
            delta=delta/scale[:,None,None]
            area=np.zeros((len(points),3),dtype=float)
            for corner in range(1,points.shape[1]-1):
                area+=np.cross(delta[:,corner],delta[:,corner+1])
            length=np.hypot.reduce(area,axis=1)
            normal=area/length[:,None]
        return normal,np.isfinite(normal).all(axis=1)&np.isfinite(scale)&(scale>0)&(length>0)

    minima={'fan_triangle':1.,'quad':1.,'ngon':1.}
    newell_min={'quad':1.,'ngon':1.}
    for kind,faces in [('fan_triangle',triangles),('quad',quads)]+[('ngon', faces) for faces in ngons]:
        for start in range(0,len(faces),65536):
            indices=faces[start:start+65536]
            reference,valid=directions(pos[indices])
            consumed=rounded[indices]
            actual,actual_valid=directions(consumed.astype(float))
            alignment=np.einsum('ij,ij->i',reference,actual)
            invalid=(~valid)|(~actual_valid)|(~np.isfinite(alignment))|(alignment<=0)
            if invalid.any():
                fail(kind,start+int(np.flatnonzero(invalid)[0]),'float32 坐标使面退化、翻转或失去有效面积')
            if len(alignment):minima[kind]=min(minima[kind],float(alignment.min()))
            if kind=='fan_triangle':continue
            # Blender's actual four-corner normal uses float32 Newell, which
            # can cancel even when stable differences show a nonzero area.
            newell=np.zeros((len(indices),3),dtype=np.float32);previous=consumed[:,-1]
            with np.errstate(over='ignore',invalid='ignore',under='ignore'):
                for corner in range(faces.shape[1]):
                    current=consumed[:,corner]
                    newell[:,0]+=(previous[:,1]-current[:,1])*(previous[:,2]+current[:,2])
                    newell[:,1]+=(previous[:,2]-current[:,2])*(previous[:,0]+current[:,0])
                    newell[:,2]+=(previous[:,0]-current[:,0])*(previous[:,1]+current[:,1])
                    previous=current
                squared=np.sum(newell*newell,axis=1,dtype=np.float32)
            length=np.hypot.reduce(newell.astype(float),axis=1)
            dot=np.einsum('ij,ij->i',newell.astype(float),reference)/np.maximum(length,1e-300)
            invalid=(~np.isfinite(squared))|(squared<=0)|(~np.isfinite(dot))|(dot<=0)
            if invalid.any():
                fail(kind,start+int(np.flatnonzero(invalid)[0]),'float32 Newell 面法线退化、翻转或溢出')
            if len(dot):newell_min[kind]=min(newell_min[kind],float(dot.min()))
    return {'checked_vertices':len(pos),'checked_fan_triangles':len(triangles),
            'checked_quads':len(quads),'finite_float32_coordinates':True,
            'nonzero_positive_fan_winding':True,'nonzero_positive_quad_winding':True,
            'nonzero_positive_quad_newell':True,'min_fan_alignment':minima['fan_triangle'],
            'min_quad_alignment':minima['quad'],'min_quad_newell_alignment':newell_min['quad'],
            'checked_ngons':sum(map(len,ngons)),'min_ngon_newell_alignment':newell_min['ngon']}


def _rotation_third(rotation):
    """One third of a proper rotation, with each resulting angle at most 60°.

    Largest-component quaternion extraction avoids the near-180° singularity.
    This is only used by the explicit Blender-compatible helper-node mode.
    """
    r=rotation;trace=float(np.trace(r))
    if trace>0:
        k=math.sqrt(max(0.,trace+1.))*2
        q=np.array([(r[2,1]-r[1,2])/k,(r[0,2]-r[2,0])/k,(r[1,0]-r[0,1])/k,.25*k])
    else:
        i=int(np.argmax(np.diag(r)));j=(i+1)%3;k=(i+2)%3
        value=math.sqrt(max(0.,1.+r[i,i]-r[j,j]-r[k,k]))*2
        q=np.empty(4);q[i]=.25*value;q[j]=(r[j,i]+r[i,j])/value;q[k]=(r[k,i]+r[i,k])/value;q[3]=(r[k,j]-r[j,k])/value
    q/=np.linalg.norm(q)
    if q[3]<0:q=-q
    length=float(np.linalg.norm(q[:3]))
    if length<1e-15:return np.eye(3)
    half_angle=math.atan2(length,float(q[3]))/3
    x,y,z=q[:3]*(math.sin(half_angle)/length);w=math.cos(half_angle)
    return np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
                     [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
                     [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])

class _BlenderRotationScene:
    """Preserve source world transforms with explicit, marked rotation helpers.

    Blender 4.3.2 loses precision when its FBX importer assigns near-gimbal
    matrices to XYZ-Euler objects. Two helpers keep the three factors away
    from that singularity. Original nodes/meshes survive; direct parent links
    change for affected nodes, so this mode is opt-in and reports the change.
    """
    def __init__(self,scene):
        self.source=scene;self.source_node_slots=len(scene.nodes)
        self.nodes=[dict(n,children=list(n['children'])) if 'children' in n else dict(n) for n in scene.nodes]
        self.data=dict(scene.data,nodes=self.nodes);self.mapping={};self.original_parents={}
        def matrix(rotation,translation,scale):
            m=np.eye(4);m[:3,:3]=rotation@np.diag(scale);m[:3,3]=translation
            return m.T.ravel().tolist()
        for i,parent,_ in scene.walk():
            self.original_parents[i]=parent
            m=scene.matrix(i);t,e,s=transform(m)
            # A fixed, documented threshold; no per-file importer optimization.
            if abs(math.cos(math.radians(float(e[1]))))>.15:continue
            third=_rotation_third(m[:3,:3]/s);start=len(self.nodes);self.mapping[i]=start
            for k in range(2):
                self.nodes.append({'name':f'STP_RotationHelper_{i}_{k+1}',
                    'matrix':matrix(third,t if k==0 else [0.,0.,0.],[1.,1.,1.]),
                    'children':[start+1 if k==0 else i],'_forgebridge_helper_for':i})
            for key in ('translation','rotation','scale'):self.nodes[i].pop(key,None)
            self.nodes[i]['matrix']=matrix(third,[0.,0.,0.],s)
        for n in self.nodes[:self.source_node_slots]:
            if 'children' in n:n['children']=[self.mapping.get(i,i) for i in n['children']]
        self.roots=[self.mapping.get(i,i) for i in scene.roots]
    def matrix(self,i):
        n=self.nodes[i]
        return np.array(n['matrix'],dtype=float).reshape(4,4).T if 'matrix' in n else self.source.matrix(i)
    def walk(self):
        def visit(i,parent,world):
            world=world@self.matrix(i);yield i,parent,world
            for child in self.nodes[i].get('children',[]):yield from visit(child,i,world)
        for root in self.roots:yield from visit(root,None,np.eye(4))
    def primitives(self,i):
        if i<self.source_node_slots:yield from self.source.primitives(i)

def export(scene,path,*,blender_compatible=False,polygon_mode='triangles',node_modes=None):
    if polygon_mode not in MODES:
        raise ValueError('未知 FBX 面类型：'+str(polygon_mode))
    if getattr(scene,'path',None) is not None and Path(path).resolve()==Path(scene.path).resolve():
        raise ValueError('FBX 输出不能覆盖输入 GLB 文件。')
    mesh_modes = {}
    if node_modes is not None:
        from .mesh_variants import LayoutScene
        active = {i for i, _, _ in scene.walk() if 'mesh' in scene.nodes[i]}
        if not node_modes.keys() <= active or any(mode not in MODES for mode in node_modes.values()):
            raise ValueError('布线设置含无效节点或面类型。')
        scene = LayoutScene(scene, node_modes, polygon_mode)
        mesh_modes = {mi: choice for mi, (_, choice) in scene.variants.items()}
    _check_polygon_budget(scene,polygon_mode,mesh_modes)
    source_entries=list(scene.walk())
    source_parents={i:parent for i,parent,_ in source_entries}
    if blender_compatible:scene=_BlenderRotationScene(scene)
    diagnostics={'blender_compatible':bool(blender_compatible),'source_nodes':len(source_entries),
                 'transform_helper_nodes':len(scene.nodes)-scene.source_node_slots if blender_compatible else 0,
                 'source_direct_parent_changes':len(scene.mapping) if blender_compatible else 0,
                 'units':'metres; UnitScaleFactor=100','geometry_origin_shifts':[],
                 'geometry_origin_guard_rejections':[],'geometry_primitives_checked':0,
                 'polygon_mode':polygon_mode,
                 'polygon_counts':{'source_triangles':0,'triangles':0,'quads':0,'polygons':0,'polygon_vertices':0},
                 'control_points':0,
                 'polygon_counts_scope':'unique_geometry_primitives',
                 'side_histogram':Counter(), 'polygon_topology':[]}
    if polygon_mode == 'ngons' or node_modes is not None:
        diagnostics['polygon_counts']['ngons'] = 0
    if node_modes is not None:
        diagnostics['polygon_mode'] = 'per_node'
        diagnostics['mesh_counts'] = {}
        diagnostics['node_meshes'] = {i: scene.nodes[i]['mesh'] for i, _, _ in source_entries if 'mesh' in scene.nodes[i]}
    with Path(path).open('wb') as out:
        entries=list(scene.walk())
        primitives=sum(sum(p.get('mode',4)==4 for p in scene.data['meshes'][scene.nodes[i]['mesh']]['primitives']) for i,_,_ in entries if 'mesh' in scene.nodes[i])
        used_meshes={scene.nodes[i]['mesh'] for i,_,_ in entries if 'mesh' in scene.nodes[i]}
        unique_primitives=sum(sum(p.get('mode',4)==4 for p in scene.data['meshes'][m]['primitives']) for m in used_meshes)
        counts={'Model':len(entries)+primitives,'Geometry':unique_primitives,'Material':unique_primitives}
        from . import __version__
        header=node('FBXHeaderExtension',children=[node('FBXHeaderVersion',[1003]),node('FBXVersion',[7400]),node('EncryptionType',[0]),node('Creator',[PRODUCT_NAME+' '+__version__])])
        settings=node('GlobalSettings',children=[node('Version',[1000]),properties([
            p('UpAxis','int',1),p('UpAxisSign','int',1),p('FrontAxis','int',2),p('FrontAxisSign','int',1),
            p('CoordAxis','int',0),p('CoordAxisSign','int',1),p('OriginalUpAxis','int',1),p('OriginalUpAxisSign','int',1),
            p('UnitScaleFactor','double',100.),p('OriginalUnitScaleFactor','double',100.)])])
        defs=node('Definitions',children=[node('Version',[100]),node('Count',[sum(counts.values())]),*[node('ObjectType',[typ],[node('Count',[count])]) for typ,count in counts.items()]])
        documents=node('Documents',children=[node('Count',[1]),node('Document',[99999,'Scene','Scene'],[properties([]),node('RootNode',[0])])])
        out.write(b'Kaydara FBX Binary  \x00\x1a\x00'+struct.pack('<I',7400))
        for item in [header,settings,documents,node('References'),defs]:out.write(encode(item,out.tell()))
        objects=ObjectSink(out);connections=[];counter=100000
        def ident():
            nonlocal counter
            counter+=1;return counter
        node_ids={i:ident() for i,_,_ in entries}
        # Keep true GLB mesh instances linked. Distinct meshes are not welded or
        # deduplicated: coincident parts can have independent editing semantics.
        mesh_objects={}
        for i,parent,world in scene.walk():
            mid=node_ids[i];name=scene.nodes[i].get('name',f'Part_{i+1}')
            t,r,s=transform(scene.matrix(i))
            if '_forgebridge_helper_for' in scene.nodes[i]:
                metadata=[node('P',['ForgeBridgeTransformHelper','bool','','U',np.int32(1)]),
                          node('P',['ForgeBridgeHelperForNode','int','Integer','U',np.int32(scene.nodes[i]['_forgebridge_helper_for'])])]
            else:
                metadata=[node('P',['ForgeBridgeNodeIndex','int','Integer','U',np.int32(i)]),
                          node('P',['ForgeBridgeSourceName','KString','','U',name]),
                          node('P',['ForgeBridgeOriginalParentIndex','int','Integer','U',np.int32(source_parents[i] if source_parents[i] is not None else -1)])]
            objects.append(node('Model',[mid,name+'\x00\x01Model','Null'],[
                node('Version',[232]),properties([p('Lcl Translation','Lcl Translation',*map(float,t)),
                p('Lcl Rotation','Lcl Rotation',*map(float,r)),p('Lcl Scaling','Lcl Scaling',*map(float,s)),
                p('RotationOrder','enum',0),p('InheritType','enum',1),
                *metadata]),node('Shading',[True]),node('Culling',['CullingOff'])]))
            connections.append(node('C',['OO',mid,node_ids[parent] if parent is not None else 0]))
            for j,(pos,tri,norm,color) in enumerate(scene.primitives(i)):
                key=(scene.nodes[i]['mesh'],j)
                child=ident();label=f'{name}_mesh_{j+1}'
                if key not in mesh_objects:
                    gid,matid=ident(),ident()
                    layout = mesh_modes.get(key[0], polygon_mode)
                    ngon_count = 0
                    long_faces = {}
                    diagnostics['polygon_counts']['source_triangles']+=len(tri)
                    if layout=='triangles':
                        pos,origin,evidence=_prepare_geometry_origin(pos,tri)
                        indices=tri.astype(np.int32).copy();indices[:,2]=-indices[:,2]-1
                        if norm is None:
                            n=np.cross(pos[tri[:,1]]-pos[tri[:,0]],pos[tri[:,2]]-pos[tri[:,0]])
                            n/=np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1e-20)
                            normals=np.repeat(n,3,axis=0)
                        else: normals=norm[tri.ravel()]
                        triangles,quad_count,polygon_count=len(tri),0,len(tri)
                    else:
                        from .topology import TopologyError, build_topology
                        prim=scene.data['meshes'][key[0]]['primitives'][j]
                        try:
                            topology=build_topology(pos,norm,tri,layout,
                                cad_runs=prim.get('extras',{}).get('forgebridgeCadRuns'))
                        except TopologyError as exc:
                            # An assembly has hundreds of parts; without the name the
                            # message cannot tell the user which one to export apart.
                            raise TopologyError(f'{name} · mesh {j+1}: {exc}') from exc
                        pos=topology.positions
                        indices,normals,guard_triangles,quads=_polygon_arrays(pos,topology.polygons,topology.normals,topology.corner_rasters)
                        ngons = _ngon_groups(topology.polygons) if layout == 'ngons' else ()
                        pos,origin,evidence=_prepare_geometry_origin(pos,guard_triangles,quads=quads,ngons=ngons)
                        evidence['guard_scope']='final_tessellation_and_polygon_newell' if ngons else 'final_polygon_fans_and_quad_newell'
                        consumer_guard=_validate_polygon_float32(pos,guard_triangles,quads,source_mesh=key[0],primitive=key[1],ngons=ngons)
                        quad_count = len(quads)
                        polygon_count = len(topology.polygons)
                        ngon_count = sum(map(len, ngons))
                        long_faces = {str(group.shape[1]):len(group) for group in ngons}
                        triangles = polygon_count - quad_count - ngon_count
                        if layout == 'ngons':
                            diagnostics['polygon_counts']['ngons'] += ngon_count
                        diagnostics['polygon_topology'].append(dict(topology.metrics,source_mesh=key[0],primitive=key[1],fbx_float32_guard=consumer_guard))
                        # Do not keep an earlier primitive's expanded topology
                        # alive while constructing the next unique mesh.
                        del topology,guard_triangles,quads,ngons
                    primitive=scene.data['meshes'][key[0]]['primitives'][j]
                    seams=primitive.get('extras',{}).get('forgebridgeCadSeams')
                    if seams is not None:
                        pos,indices=_weld_cad_controls(pos,indices,seams)
                    diagnostics['control_points']+=len(pos)
                    counts=diagnostics['polygon_counts']
                    counts['triangles']+=triangles;counts['quads']+=quad_count
                    counts['polygons']+=polygon_count;counts['polygon_vertices']+=indices.size
                    histogram = {**long_faces}
                    if triangles:histogram['3']=int(triangles)
                    if quad_count:histogram['4']=int(quad_count)
                    diagnostics['side_histogram'].update(histogram)
                    if node_modes is not None:
                        totals = diagnostics['mesh_counts'].setdefault(key[0], dict(triangles=0,quads=0,ngons=0,polygons=0,engine_triangles=0,vertices=0))
                        totals.setdefault('side_histogram',Counter()).update(histogram)
                        for field, value in [('triangles',triangles), ('quads',quad_count), ('ngons',ngon_count),
                                             ('polygons',polygon_count), ('engine_triangles',indices.size-2*polygon_count),
                                             ('vertices',len(pos))]:
                            totals[field] += value
                    diagnostics['geometry_primitives_checked']+=1
                    if evidence['newell_invalid_before']:
                        record=dict(evidence,source_mesh=key[0],primitive=key[1])
                        diagnostics['geometry_origin_shifts' if evidence['applied'] else 'geometry_origin_guard_rejections'].append(record)
                    mesh_objects[key]=(gid,matid,origin)
                    objects.append(node('Geometry',[gid,label+'\x00\x01Geometry','Mesh'],[
                        node('Vertices',[pos]),node('PolygonVertexIndex',[indices]),node('GeometryVersion',[124]),
                        node('LayerElementNormal',[0],[node('Version',[101]),node('Name',['']),node('MappingInformationType',['ByPolygonVertex']),node('ReferenceInformationType',['Direct']),node('Normals',[normals])]),
                        node('LayerElementMaterial',[0],[node('Version',[101]),node('Name',['']),node('MappingInformationType',['AllSame']),node('ReferenceInformationType',['IndexToDirect']),node('Materials',[np.array([0],dtype=np.int32)])]),
                        node('Layer',[0],[node('Version',[100]),node('LayerElement',children=[node('Type',['LayerElementNormal']),node('TypedIndex',[0])]),node('LayerElement',children=[node('Type',['LayerElementMaterial']),node('TypedIndex',[0])])])]))
                    # glTF base color and FBX diffuse properties use linear RGB.
                    # Alpha endpoints need explicit Opacity/TransparentColor:
                    # stock Blender otherwise imports alpha=0 as fully opaque.
                    alpha=float(color[3])
                    transparent=(1-alpha,)*3 if alpha<1e-5 or alpha>1-1e-5 else color[:3]
                    objects.append(node('Material',[matid,label+'\x00\x01Material',''],[
                        node('Version',[102]),node('ShadingModel',['phong']),node('MultiLayer',[0]),
                        properties([p('DiffuseColor','Color',*map(float,color[:3])),p('DiffuseFactor','Number',1.),
                                    p('TransparencyFactor','Number',1-alpha),p('Opacity','Number',alpha),
                                    p('TransparentColor','Color',*map(float,transparent)),p('Shininess','Number',20.)])]))
                else:
                    gid,matid,origin=mesh_objects[key]
                objects.append(node('Model',[child,label+'\x00\x01Model','Mesh'],[
                    node('Version',[232]),properties([p('Lcl Translation','Lcl Translation',*map(float,origin)),p('Lcl Rotation','Lcl Rotation',0.,0.,0.),p('Lcl Scaling','Lcl Scaling',1.,1.,1.),
                    node('P',['ForgeBridgeGeometryOrigin','Vector3D','','U',*map(float,origin)]),
                    node('P',['ForgeBridgeMeshInstanceName','KString','','U',label])]),node('Shading',[True]),node('Culling',['CullingOff'])]))
                connections.extend([node('C',['OO',child,mid]),node('C',['OO',gid,child]),node('C',['OO',matid,child])])
        objects.finish()
        for item in [node('Connections',children=connections),node('Takes',children=[node('Current',[''])])]:out.write(encode(item,out.tell()))
        out.write(b'\0'*13)
        out.write(bytes.fromhex('fa bc ab 09 d0 c8 d4 66 b1 76 fb 83 1c f7 26 7e'))
        out.write(b'\0'*((-out.tell())%16))
        out.write(struct.pack('<I',7400)+b'\0'*120+bytes.fromhex('f8 5a 8c 6a de f5 d9 7e ec e9 0c e3 75 8f 29 0b'))

    return diagnostics

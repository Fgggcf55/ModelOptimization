"""Minimal, bounded glTF 2.0 reader for our embedded, uncompressed OCCT GLB output."""
import json
import mmap
import os
import struct
import time
from pathlib import Path
import numpy as np

DTYPES = {5120: 'i1', 5121: 'u1', 5122: '<i2', 5123: '<u2', 5125: '<u4', 5126: '<f4'}
WIDTHS = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def _replace(temp, path, attempts=6):
    """os.replace, retried while Windows holds the destination open.

    An antivirus or the indexer can hold the file being replaced for a few
    milliseconds and Windows answers PermissionError; that made t08 fail inside
    the full suite while it passed on its own (round 172).
    """
    for attempt in range(attempts):
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05 * (attempt + 1))

def normalize_axes(path,up):
    if up not in ('y','z'): raise ValueError('向上轴必须是 Y 或 Z。')
    scene=Scene(path)
    if up=='z':
        rotation=np.array([[1,0,0,0],[0,0,1,0],[0,-1,0,0],[0,0,0,1]],dtype=float)
        for i in scene.roots:
            matrix=rotation@scene.matrix(i)
            for key in ('translation','rotation','scale'): scene.nodes[i].pop(key,None)
            scene.nodes[i]['matrix']=matrix.T.ravel().tolist()
    from . import PRODUCT_NAME, __version__
    scene.data['asset']['generator']=PRODUCT_NAME+' '+__version__
    scene.data['asset']['extras']={'source_up':up,'output_up':'y','units':'meter'}
    raw=json.dumps(scene.data,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    raw+=b' '*((-len(raw))%4)
    binary_size=scene.binary_size;size=28+len(raw)+binary_size
    if size>=2**32:raise ValueError('GLB 文件超过 4 GiB 格式上限，请拆分装配。')
    temp=Path(str(path)+'.axes.tmp')
    try:
        with temp.open('wb') as out:
            out.write(struct.pack('<4sII',b'glTF',2,size));out.write(struct.pack('<I4s',len(raw),b'JSON'));out.write(raw)
            out.write(struct.pack('<I4s',binary_size,b'BIN\0'))
            for start in range(0,binary_size,4*1024*1024):
                offset=scene.binary_offset+start;out.write(scene._buffer[offset:offset+min(4*1024*1024,binary_size-start)])
        scene.close();_replace(temp,path)
    finally:
        scene.close()
        if temp.exists():temp.unlink()

class Scene:
    def __init__(self, path):
        self.path = Path(path)
        self._file=self.path.open('rb');self._buffer=None
        if self.path.stat().st_size<20:
            self.close();raise ValueError('文件不是有效的 GLB。')
        self._buffer=mmap.mmap(self._file.fileno(),0,access=mmap.ACCESS_READ)
        raw = self._buffer
        if len(raw) < 20 or raw[:4] != b'glTF':
            raise ValueError('文件不是有效的 GLB。')
        _, version, size = struct.unpack_from('<4sII', raw)
        if version != 2 or size != len(raw):
            raise ValueError('GLB 版本或文件长度不正确。')
        offset = 12
        self.data = None
        self.binary_offset=0;self.binary_size=0
        while offset < len(raw):
            if offset+8>len(raw):raise ValueError('GLB 数据块头被截断。')
            length, tag = struct.unpack_from('<I4s', raw, offset)
            offset += 8
            if offset + length > len(raw):
                raise ValueError('GLB 数据块被截断。')
            if tag == b'JSON': self.data = json.loads(raw[offset:offset + length])
            elif tag == b'BIN\0': self.binary_offset=offset;self.binary_size=length
            offset += length
        if self.data is None: raise ValueError('GLB 缺少场景信息。')
        self.nodes = self.data.get('nodes', [])
        self.roots = self.data.get('scenes', [{}])[self.data.get('scene', 0)].get('nodes', [])

    def close(self):
        if getattr(self,'_buffer',None) is not None:
            self._buffer.close();self._buffer=None
        if getattr(self,'_file',None) is not None:
            self._file.close();self._file=None
    def __del__(self):
        try:self.close()
        except (BufferError,OSError):pass

    def accessor(self, index):
        a = self.data['accessors'][index]
        if 'sparse' in a: raise ValueError('暂不支持稀疏 GLB 数据。')
        v = self.data['bufferViews'][a['bufferView']]
        if v.get('buffer', 0) != 0: raise ValueError('GLB 包含外部数据。')
        dtype = np.dtype(DTYPES[a['componentType']])
        width, count = WIDTHS[a['type']], a['count']
        stride = v.get('byteStride', width * dtype.itemsize)
        start = v.get('byteOffset', 0) + a.get('byteOffset', 0)
        end = start + max(0, count - 1) * stride + (width * dtype.itemsize if count else 0)
        if end > self.binary_size or start<0 or count<0 or stride<width*dtype.itemsize: raise ValueError('GLB 顶点数据越界。')
        return np.ndarray((count, width), dtype=dtype, buffer=self._buffer,
                          offset=self.binary_offset+start, strides=(stride, dtype.itemsize))

    def matrix(self, index):
        n = self.nodes[index]
        if 'matrix' in n: return np.array(n['matrix'], dtype=float).reshape(4, 4).T
        x,y,z,w = n.get('rotation', [0,0,0,1])
        m = np.eye(4)
        m[:3,:3] = np.array([
            [1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
            [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
            [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]]) @ np.diag(n.get('scale',[1,1,1]))
        m[:3,3] = n.get('translation',[0,0,0])
        return m

    def walk(self):
        def visit(i, parent, world, active):
            if i in active: raise ValueError('场景树存在循环。')
            world = world @ self.matrix(i)
            yield i, parent, world
            for child in self.nodes[i].get('children',[]):
                yield from visit(child, i, world, active | {i})
        for root in self.roots: yield from visit(root, None, np.eye(4), set())

    def primitives(self, node_index, need_normals=True):
        n = self.nodes[node_index]
        if 'mesh' not in n: return
        for primitive in self.data['meshes'][n['mesh']]['primitives']:
            if primitive.get('mode',4) != 4: continue
            pos = self.accessor(primitive['attributes']['POSITION']).astype(np.float64)
            idx = self.accessor(primitive['indices']).ravel().astype(np.int64) if 'indices' in primitive else np.arange(len(pos))
            if len(idx) % 3 or (len(idx) and idx.max() >= len(pos)): raise ValueError('无效三角形索引。')
            tri = idx.reshape(-1,3)
            normal = self.accessor(primitive['attributes']['NORMAL']).astype(float) if need_normals and 'NORMAL' in primitive['attributes'] else None
            mats = self.data.get('materials',[])
            mat = mats[primitive['material']] if 'material' in primitive else {}
            color = mat.get('pbrMetallicRoughness',{}).get('baseColorFactor',[.66,.72,.8,1])
            yield pos, tri, normal, color

    def summary(self):
        vertices = triangles = meshes = 0
        bounds = []
        tree = []
        for i,parent,world in self.walk():
            tree.append({'id':i,'parent':parent,'name':self.nodes[i].get('name',f'部件 {i+1}')})
            for pos,tri,normal,color in self.primitives(i,need_normals=False):
                vertices += len(pos); triangles += len(tri); meshes += 1
                if len(pos):
                    p = pos @ world[:3,:3].T + world[:3,3]
                    bounds += [p.min(0),p.max(0)]
        if not triangles: raise ValueError('没有可导出的三角网格；输入可能只有线框。')
        box=np.array(bounds)
        return {'vertices':vertices,'triangles':triangles,'mesh_primitives':meshes,
                'nodes':len(tree),'tree':tree,'bounds_m':[box.min(0).tolist(),box.max(0).tolist()],
                'size_mm':((box.max(0)-box.min(0))*1000).tolist()}

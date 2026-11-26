"""Assemble cached part meshes only for an explicit whole-assembly export."""
import copy
import json
import shutil
import struct
import tempfile

import numpy as np
from . import PRODUCT_NAME, __version__
from .glb import Scene


def local_matrix(row, meters=False):
    m = np.eye(4)
    m[:3] = np.asarray(row['local']).reshape(3,4)
    if meters:
        m[:3,3] *= .001
    return m


def _material_textures(value, offset):
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower().endswith('texture') and isinstance(child, dict) and 'index' in child:
                child['index'] += offset
            else:
                _material_textures(child, offset)
    elif isinstance(value, list):
        for child in value:
            _material_textures(child, offset)


def _append_part(out, stream, path):
    scene = Scene(path)
    try:
        data = scene.data
        offsets = {k:len(out[k]) for k in ('bufferViews','accessors','materials','images','textures','samplers')}
        part_nodes = [(i,w) for i,_,w in scene.walk() if 'mesh' in scene.nodes[i]]
        if len(part_nodes) != 1:
            raise ValueError('局部网格应只包含一个部件。')
        node_id, local = part_nodes[0]
        mesh = copy.deepcopy(data['meshes'][scene.nodes[node_id]['mesh']])
        for prim in mesh['primitives']:
            prim['attributes'] = {k:v+offsets['accessors'] for k,v in prim['attributes'].items()}
            if 'indices' in prim:
                prim['indices'] += offsets['accessors']
            if 'material' in prim:
                prim['material'] += offsets['materials']
        mesh_id = len(out['meshes'])
        out['meshes'].append(mesh)
        position = stream.tell()
        for view in data.get('bufferViews',[]):
            out['bufferViews'].append(dict(view, buffer=0, byteOffset=position+view.get('byteOffset',0)))
        for accessor in data.get('accessors',[]):
            out['accessors'].append(dict(accessor, bufferView=accessor['bufferView']+offsets['bufferViews']))
        for mat in data.get('materials',[]):
            mat = copy.deepcopy(mat)
            _material_textures(mat,offsets['textures'])
            out['materials'].append(mat)
        for img in data.get('images',[]):
            img = dict(img)
            if 'bufferView' in img:
                img['bufferView'] += offsets['bufferViews']
            out['images'].append(img)
        for texture in data.get('textures',[]):
            texture = copy.deepcopy(texture)
            if 'source' in texture:
                texture['source'] += offsets['images']
            if 'sampler' in texture:
                texture['sampler'] += offsets['samplers']
            for ext in texture.get('extensions',{}).values():
                if 'source' in ext:
                    ext['source'] += offsets['images']
            out['textures'].append(texture)
        out['samplers'].extend(data.get('samplers',[]))
        for key in ('extensionsUsed','extensionsRequired'):
            if key in data:
                out[key] = sorted(set(out.get(key,[])) | set(data[key]))
        for off in range(0,scene.binary_size,4*1024*1024):
            start = scene.binary_offset+off
            stream.write(scene._buffer[start:start+min(4*1024*1024,scene.binary_size-off)])
        stream.write(bytes(-stream.tell()%4))
        return mesh_id, local
    finally:
        scene.close()


def assemble(rows, mesh_files, up, output):
    roots, nodes, seen = [], [], {}
    out = {k:[] for k in ('meshes','materials','bufferViews','accessors','textures','images','samplers')}
    out.update(asset={'version':'2.0','generator':PRODUCT_NAME+' '+__version__, 'extras':{'source_up':up,'output_up':'y','units':'meter'}},scene=0,scenes=[{'nodes':roots}],nodes=nodes)
    rotation = np.array([[1,0,0,0],[0,0,1,0],[0,-1,0,0],[0,0,0,1]])
    with tempfile.TemporaryFile(dir=output.parent) as blob:
        for row in rows:
            i=row['id']
            parent=row['parent']
            m=local_matrix(row, meters=True)
            if i!=len(nodes):
                raise ValueError('CAD 场景树索引不连续。')
            n={'name':row['name']}
            nodes.append(n)
            if parent is None:
                roots.append(i)
                if up=='z':
                    m=rotation@m
            else:
                nodes[parent].setdefault('children',[]).append(i)
            path=mesh_files.get(i)
            if path is not None:
                if path not in seen:
                    seen[path]=_append_part(out,blob,path)
                n['mesh'],part_local=seen[path]
                m=m@part_local
            if not np.array_equal(m,np.eye(4)):
                n['matrix']=m.T.ravel().tolist()
        if not seen:
            raise ValueError('装配没有可导出的曲面。')
        size=blob.tell()
        out['buffers']=[{'byteLength':size}]
        for k in ('materials','textures','images','samplers'):
            if not out[k]:
                out.pop(k)
        raw=json.dumps(out,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
        raw+=b' '*(-len(raw)%4)
        length=28+len(raw)+size
        if length>=2**32:
            raise ValueError('GLB 超过 4 GiB 格式上限，请拆分装配。')
        with output.open('wb') as f:
            f.write(struct.pack('<4sIII4s',b'glTF',2,length,len(raw),b'JSON'))
            f.write(raw)
            f.write(struct.pack('<I4s',size,b'BIN\0'))
            blob.seek(0)
            shutil.copyfileobj(blob,f,4*1024*1024)

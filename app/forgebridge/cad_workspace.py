"""Part-scoped CAD editing. A work record references exact XCAF parts and local mesh variants."""
from collections import Counter
from contextlib import ExitStack
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import uuid

from . import __version__
from .convert import emit
from .glb import Scene
from .mesh_variants import part_rows
from .staged import DEFAULT, _check_layouts, _check_revision, _json, _publish_bundle, _record_lock, _rules
from .surface_settings import surface_settings

SCHEMA = 'forgebridge.cad.v2'


def home():
    base=os.environ.get('LOCALAPPDATA') if os.name=='nt' else os.environ.get('XDG_DATA_HOME')
    return Path(os.environ.get('FORGEBRIDGE_CAD_HOME') or (Path(base or Path.home()/'.local/share')/'ForgeBridge'/'CAD')).resolve()


def _atomic(path, obj):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.forgebridge-', delete=False) as f:
        tmp=Path(f.name)
    try:
        _json(tmp,obj)
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def _info(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def store_for(path, doc):
    uid=str(uuid.UUID(doc['id']))
    name=doc['store']
    if name in ('','.','..') or Path(name).name!=name:
        raise ValueError('CAD 工作目录名称无效。')
    candidates=[path.parent/name]
    if doc.get('store_external'):
        candidates.append(home()/'projects'/uid)
    # A first save promotes only the directory entry. This pointer also allows
    # a suspended draft to recover if its worker exited while publishing.
    redirect=path.parent/'relocated.json'
    if doc.get('draft') and redirect.is_file():
        candidates.append(Path(_info(redirect)['path']))
    for store in candidates:
        marker=store/'identity'
        if marker.is_file() and marker.read_text()==uid:
            return store
    raise ValueError('找不到与工作记录匹配的 CAD 部件目录：'+name)


def _check_record(doc):
    if doc.get('schema')!=SCHEMA:
        raise ValueError('不是 CAD 部件工作记录。')
    uuid.UUID(doc['id'])
    for i,row in enumerate(doc['tree']):
        if row['id']!=i or (row['parent'] is not None and not 0<=row['parent']<i):
            raise ValueError('CAD 场景树无效。')
        if row['definition'] is not None and (type(row['definition'])!=int or row['definition']<0):
            raise ValueError('CAD 部件编号无效。')
    for entry in doc['variants'].values():
        if len(entry['key'])!=64 or any(c not in '0123456789abcdef' for c in entry['key']):
            raise ValueError('网格缓存标识无效。')


def _rows(doc):
    rows=[]
    for row in doc['tree']:
        value=doc['variants'].get(str(row['id']),{})
        rows.append(dict(row, mesh=row['definition'], has_cad_surface=bool(row['cad_faces']),
                         triangles=value.get('triangles',0), source_triangles=value.get('source_triangles',0),
                         vertices=value.get('vertices',0), source_vertices=value.get('source_vertices',0),
                         variant=value.get('key'), surface_parameters=value.get('surface_parameters'),
                         cad_fallback=value.get('cad_fallback') or doc.get('fallbacks',{}).get(str(row['id']))))
    return rows


def describe(path,doc,store,task):
    rows=_rows(doc)
    names={row['id']:row['name'] for row in rows}
    fallbacks=[dict(id=int(key), name=names.get(int(key), ''), reason=reason)
               for key,reason in sorted((doc.get('fallbacks') or {}).items())]
    return dict(task=task, cad=True, project=str(path),project_id=doc['id'],revision=doc['revision'],import_only=bool(doc.get('draft')),
                fallbacks=fallbacks,
                source=doc['source_name'],source_path=doc['source_path'],up=doc['up'],store=str(store),tree=rows,rules=doc['rules'],nodes=len(rows),
                preferred_format=doc['preferred_format'],blender_compatible=doc.get('blender_compatible',False),
                base_triangles=sum(r['source_triangles'] for r in rows),triangles=sum(r['triangles'] for r in rows),
                base_vertices=sum(r['source_vertices'] for r in rows),vertices=sum(r['vertices'] for r in rows),output=str(path))


def load(source,folder,up='z'):
    from .cad_source import describe_assembly
    source=Path(source).resolve()
    folder=Path(folder).resolve()
    if up not in ('z','y') or not source.is_file() or source.suffix.lower() not in ('.step','.stp'):
        raise ValueError('请选择有效的 STEP 或 STP 模型。')
    folder.mkdir(parents=True,exist_ok=False)
    try:
        store=folder/'parts'
        store.mkdir()
        uid=str(uuid.uuid4())
        (store/'identity').write_text(uid)
        rows,_=describe_assembly(source,store,emit)
        doc=dict(schema=SCHEMA,id=uid,revision=0,tree=rows,up=up,source_name=source.name,source_path=str(source),
                 source_size=source.stat().st_size,
                 rules={},variants={},store='parts',draft=True,preferred_format='GLB',blender_compatible=False)
        path=folder/'scene.forgebridge.json'
        _json(path,doc)
        emit('progress',percent=90,message='显示原始 CAD 曲面与边界')
        return describe(path,doc,store,'load')
    except BaseException:
        shutil.rmtree(folder,ignore_errors=True)
        raise


def _digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False).encode()).hexdigest()


UNDO_LEVELS = 4


def _undo_levels(target):
    """Backup chain: ``x.glb.bak`` is the newest, ``x.glb.bak.3`` the oldest."""
    return [target.with_suffix(target.suffix + '.bak')] + [
        target.with_suffix(target.suffix + f'.bak.{n}') for n in range(1, UNDO_LEVELS)]


def _push_backup(target):
    levels = _undo_levels(target)
    if levels[-1].is_file():
        levels[-1].unlink()
    for index in range(len(levels) - 1, 0, -1):
        if levels[index - 1].is_file():
            shutil.move(str(levels[index - 1]), str(levels[index]))
    shutil.copyfile(target, levels[0])


def _pop_backup(target):
    levels = _undo_levels(target)
    if not levels[0].is_file():
        return False
    shutil.copyfile(levels[0], target)
    levels[0].unlink()
    for index in range(1, len(levels)):
        if levels[index].is_file():
            shutil.move(str(levels[index]), str(levels[index - 1]))
    return True


def _edit_variants(doc, store, edits):
    """Apply manual mesh edits to existing part variants (four undo levels)."""
    from . import mesh_edit
    reports = {}
    for key, spec in (edits or {}).items():
        k = str(key)
        variant = doc['variants'].get(k)
        if not variant:
            raise ValueError('请先转换该部件，再进行手工编辑。')
        target = store / (variant['key'] + '.glb')
        if not target.is_file():
            raise ValueError('找不到该部件的网格缓存，请重新转换。')
        if spec.get('undo'):
            if not _pop_backup(target):
                raise ValueError('没有可撤回的网格编辑。')
            report = {'undo': True}
        else:
            _push_backup(target)
            report = mesh_edit.edit_part(target, spec.get('ops') or {})
        scene = Scene(target)
        try:
            summary = scene.summary()
        finally:
            scene.close()
        variant['triangles'] = summary['triangles']
        variant['vertices'] = summary['vertices']
        detail = store / (variant['key'] + '.result.json')
        if detail.is_file():
            info = _info(detail)
            info.update(triangles=summary['triangles'], vertices=summary['vertices'])
            _atomic(detail, info)
        # The mesh is no longer the one the CAD layout validated: drop the
        # per-layout "checked" markers so the next polygon build re-verifies it.
        for mode in ('triangles', 'quads_triangles', 'ngons', 'quads'):
            marker = store / f'{variant["key"]}.{mode}.checked'
            if marker.is_file():
                marker.unlink()
        reports[k] = report
    return {'mesh_edit': reports}


def pave_limit():
    """Triangle count above which a closed part keeps its triangles.

    Paving rebuilds every face from its analytic surface, so the cells it makes
    follow the surface, not the source triangles -- but on a 154 m hull at
    0.1 mm that still means tens of millions of cells, tens of minutes of work,
    and a polygon layout the limits refuse afterwards. A part this dense is
    better served by the triangles the CAD mesh already carries, so the variant
    stops before the retessellation and says so in ``cad_fallback``.
    ``FORGEBRIDGE_PAVE_MAX_TRIANGLES=0`` removes the cap.
    """
    raw=os.environ.get('FORGEBRIDGE_PAVE_MAX_TRIANGLES')
    try:
        return max(0,int(raw)) if raw not in (None,'') else 4_000_000
    except ValueError:
        return 4_000_000


def part_variant(store,row,rule,scope):
    from .cad_source import baseline
    from .simplification import simplify_glb
    from .output_quality import audit, require_valid_structure
    ident = row['definition']
    base_key = _digest([__version__, ident, row.get('color')])
    base = store/(base_key+'.glb')
    meta = store/(base_key+'.json')
    # A wiring mode owns edge flow even at 100% retention, so it needs its own
    # variant mesh instead of reusing the untouched baseline. The mode itself is
    # not part of a reduced variant's key: one retessellation serves every layout.
    wiring = rule['mode'] != 'triangles'
    key = (base_key if rule['ratio'] == 1. and not wiring else
           _digest([base_key, rule['ratio'], 'cad_wiring' if rule['ratio'] == 1. else '',
                    surface_settings(rule), row.get('reference_span', 0.)]))
    mesh = store/(key+'.glb')
    details = store/(key+'.result.json')
    quiet = lambda *args, **kwargs: None
    limit = pave_limit()
    if details.is_file() and mesh.is_file():
        result = _info(details)
        if result.get('pave_skipped') and result.get('pave_limit') != limit:
            # The cap moved since this variant was cached; rebuild it under the new one.
            details.unlink(missing_ok=True)
            mesh.unlink(missing_ok=True)
    if details.is_file() and mesh.is_file():
        result = _info(details)
        scope['reused'] += 1
    else:
        with tempfile.TemporaryDirectory(dir=store, prefix='.part-') as temp:
            work = Path(temp)/'part.glb'
            if not base.exists() or not meta.exists():
                scope['cad_definitions_read'].append(ident)
                b = baseline(store/f'{ident}.xbf', work, row.get('color'), quiet,
                             name=row.get('name',''))
                os.replace(work,base)
                _atomic(meta,b)
            else:
                b = _info(meta)
            dense = bool(wiring and limit and b['triangles'] > limit)
            result = dict(key=key, node=b.get('node',0), source_triangles=b['triangles'], source_vertices=b['vertices'],
                          triangles=b['triangles'], vertices=b['vertices'], surface_parameters=None, cad_fallback=None)
            if dense:
                result['pave_skipped'] = True
                result['pave_limit'] = limit
            if key != base_key:
                shutil.copyfile(base,work)
                simplify_glb(work,rule['ratio'],quiet,
                             cad_surfaces=None if dense else b['surfaces'],
                             default_policy=surface_settings(rule),
                             reference_span=row.get('reference_span',0.),
                             cad_wiring=None if dense else (True if wiring else None))
                scene = Scene(work)
                try:
                    require_valid_structure(audit(scene))
                    part = next(p for p in part_rows(scene) if p['mesh'] is not None)
                    for field in ('triangles','vertices','surface_parameters','cad_fallback'):
                        result[field] = part[field]
                finally:
                    scene.close()
                os.replace(work,mesh)
            if dense:
                # After the part fields, so the CAD mesh's own fallback cannot hide it.
                result['cad_fallback']=(f"部件 {b['triangles']:,} 三角面超过多边面铺格上限 {limit:,}，"
                                        '此部件按三角面导出；调粗精度或设置 FORGEBRIDGE_PAVE_MAX_TRIANGLES 可再试铺格')
            _atomic(details,result)
            scope['computed'] += 1
    mode = rule['mode']
    if mode != 'triangles' and not result.get('pave_skipped'):
        checked = store/f'{key}.{mode}.checked'
        if not checked.exists():
            _check_layouts(mesh,{str(result['node']):rule},{})
            checked.touch()
    return result


def _persist(draft,doc,store,target,export_files):
    target=Path(target).resolve()
    target.parent.mkdir(parents=True,exist_ok=True)
    if target==draft or not target.name.endswith('.forgebridge.json'):
        raise ValueError('请为工作记录选择新的文件名。')
    dest=target.parent/(target.name.removesuffix('.forgebridge.json')+'.cad')
    external=False
    if store.stat().st_dev!=target.parent.stat().st_dev:
        dest=home()/'projects'/doc['id']
        dest.parent.mkdir(parents=True,exist_ok=True)
        external=True
    with _record_lock(target):
        if target.exists() or (dest.exists() and dest!=store):
            raise FileExistsError('工作记录或配套 CAD 目录已存在，请更换文件名。')
        new=dict(doc,store=(target.name.removesuffix('.forgebridge.json')+'.cad'),store_external=external,draft=False)
        _atomic(draft.parent/'relocated.json',{'path':str(dest)})
        if dest!=store:
            os.rename(store,dest)
        try:
            with tempfile.TemporaryDirectory(dir=target.parent) as t:
                f=Path(t)/'record.json'
                _json(f,new)
                _publish_bundle([*export_files,(f,target)])
        except BaseException:
            if dest!=store:
                os.rename(dest,store)
            raise
    return target,new,dest


def _export(doc,store,dest,fmt,scope,original=False,publish=_publish_bundle):
    from .cad_export import assemble
    from .cad_source import UndiscretizedPart
    from .fbx import export as write_fbx
    from .topology import TopologyError, layout_limits
    dest=Path(dest).resolve()
    max_faces,max_vertices=layout_limits()
    report=Path(str(dest)+'.report.json')
    dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.suffix.lower()!='.'+fmt.lower() or dest.exists() or report.exists():
        raise ValueError('导出请选择与格式一致的新文件名。')
    paths={}
    broken=[]
    original_tri=original_vert=after_tri=after_vert=components=0
    leaf=[r for r in doc['tree'] if r['cad_faces']]
    modes={}
    degraded={}
    for j,row in enumerate(leaf):
        i=row['id']
        k=str(i)
        rule=DEFAULT if original else doc['rules'].get(k,DEFAULT)
        recorded=(doc.get('fallbacks') or {}).get(k)
        record=None if original else doc['variants'].get(k)
        if record and (store/(record['key']+'.glb')).is_file():
            scope['reused']+=1
        else:
            if j%20==0:
                emit('progress',percent=15+int(60*j/max(len(leaf),1)),message=f'整套导出 · 补齐部件 {j+1}/{len(leaf)}')
            if recorded:
                # A part that refused its polygon layout on apply keeps its triangles.
                rule=dict(rule,mode='triangles')
            try:
                record=part_variant(store,row,rule,scope)
            except TopologyError as exc:
                # The layout was refused after the cells were built. Stopping here
                # would lose every other part, so this node drops to triangles and
                # the report names it.
                degraded[row['name']]=str(exc)
                emit('progress',percent=15+int(60*j/max(len(leaf),1)),message='按三角面导出 · '+row['name'])
                try:
                    record=part_variant(store,row,dict(rule,mode='triangles'),scope)
                except UndiscretizedPart as fallback:
                    broken.append(fallback)
                    continue
            except UndiscretizedPart as exc:
                broken.append(exc)
                continue
        paths[i]=store/(record['key']+'.glb')
        components+=1
        original_tri+=record['source_triangles']
        original_vert+=record['source_vertices']
        after_tri+=record['triangles']
        after_vert+=record['vertices']
        mode=rule['mode']
        if recorded:
            degraded[row['name']]=recorded
        elif not original and mode!='triangles':
            # A part whose paving fell back keeps its triangles; if that dense mesh
            # is already over the layout limits, asking for the layout again only
            # aborts the whole assembly, so this node stays triangles and the
            # report says why.
            faces=record['triangles']*(3 if mode=='quads' else 1)
            if record.get('pave_skipped'):
                degraded[row['name']]=record.get('cad_fallback') or '铺格已跳过'
            elif record.get('cad_fallback') and (faces>max_faces or record['vertices']>max_vertices):
                degraded[row['name']]=record['cad_fallback']
            else:
                modes[i]=mode
    if broken:
        detail='、'.join(f'{item.part}（{item.faces} 个面）' for item in broken[:8])
        more=f' 等 {len(broken)} 个部件' if len(broken)>8 else ''
        raise UndiscretizedPart(
            f'以下部件存在未能完整离散的 CAD 曲面，已停止导出：{detail}{more}',
            part=broken[0].part, faces=sum(item.faces for item in broken))
    with tempfile.TemporaryDirectory(prefix='.forgebridge-',dir=dest.parent) as t:
        folder=Path(t)
        glb=folder/'assembled.glb'
        assemble(doc['tree'],paths,doc['up'],glb)
        scene=Scene(glb)
        try:
            from .output_quality import audit, require_valid_structure
            require_valid_structure(audit(scene))
            if fmt=='FBX':
                out=folder/'assembled.fbx'
                fbx=write_fbx(scene,out,node_modes=modes,blender_compatible=doc.get('blender_compatible',False))
                counter=Counter()
                hist=Counter()
                for mesh in fbx['node_meshes'].values():
                    vals=fbx['mesh_counts'][mesh]
                    counter.update({k:vals.get(k,0) for k in ('vertices','engine_triangles','triangles','quads','ngons','polygons')})
                    hist.update(vals['side_histogram'])
                counts=dict(counter,side_histogram=dict(hist))
            else:
                out=glb
                counts=dict(vertices=after_vert,engine_triangles=after_tri,triangles=after_tri,quads=0,ngons=0,polygons=after_tri,side_histogram={'3':after_tri})
        finally:
            scene.close()
        totals=dict(base_triangles=original_tri,base_vertices=original_vert,triangles=after_tri,vertices=after_vert)
        report_body=dict(source=doc['source_name'],nodes=len(doc['tree']),parts=components,rules={} if original else doc['rules'],file_counts=counts,scope=scope,**totals)
        if degraded:report_body['degraded_to_triangles']=degraded
        _json(folder/'report.json',report_body)
        preview=dest
        if fmt=='FBX':
            preview=store/('export-'+_digest([doc['rules'] if not original else {},doc['up']])+'.glb')
            try:
                os.replace(glb,preview)
            except OSError as exc:
                if exc.errno != errno.EXDEV:
                    raise
                with tempfile.TemporaryDirectory(dir=store, prefix='.export-') as temp:
                    cached = Path(temp)/'preview.glb'
                    shutil.copyfile(glb,cached)
                    os.replace(cached,preview)
        publish([(out,dest),(folder/'report.json',report)])
    result=dict(preview=str(preview),output=str(dest),file_counts=counts,output_bytes=dest.stat().st_size,export_totals=totals)
    if degraded:result['degraded_to_triangles']=degraded
    return result


def process(path, *, action='open', edits=None, revision=None, destination=None, output_format=None,
            blender_compatible=None, save_record=None, reset=False):
    started=time.monotonic()
    path=Path(path).resolve()
    doc=_info(path)
    _check_record(doc)
    _check_revision(doc,revision)
    store=store_for(path,doc)
    fmt=output_format or doc['preferred_format']
    scope=dict(selected=[],cad_definitions_read=[],computed=0,reused=0)
    if fmt not in ('GLB','FBX'):
        raise ValueError('导出格式无效。')
    if action=='open':
        return describe(path,doc,store,'open')
    if action not in ('base','apply','export','edit'):
        raise ValueError('未知 CAD 操作。')
    original_doc=doc
    doc=dict(doc,preferred_format=fmt,blender_compatible=doc.get('blender_compatible',False) if blender_compatible is None else bool(blender_compatible),rules=dict(doc['rules']),variants=dict(doc['variants']))
    if action=='apply':
        if not edits:
            raise ValueError('请先选择要处理的部件。')
        from .cad_source import UndiscretizedPart
        from .topology import TopologyError
        reset_keys={str(k) for k,v in edits.items() if isinstance(v,dict) and v.get('reset') is True}
        validated=_rules({k:(dict(DEFAULT) if k in reset_keys else v) for k,v in edits.items()},_rows(doc))
        total=len(edits)
        broken=[]
        for j,key in enumerate(edits):
            i=int(key)
            k=str(i)
            row=doc['tree'][i]
            scope['selected'].append(i)
            if reset or k in reset_keys:
                doc['variants'].pop(k,None)
                doc['rules'].pop(k,None)
                continue
            rule=validated.get(k,DEFAULT)
            emit('progress',percent=15+int(75*j/total),message=f'仅处理所选部件 {j+1}/{total} · {row["name"]}')
            try:
                doc['variants'][k]=part_variant(store,row,rule,scope)
            except TopologyError as exc:
                # The cells were built but their polygon layout is over the limits:
                # keep the part on triangles so the assembly can still be exported,
                # and leave the reason on the rule for the tree and the report.
                note=f'多边面布局超出上限，按三角面导出：{exc}'
                doc['variants'][k]=part_variant(store,row,dict(rule,mode='triangles'),scope)
                doc['rules'][k]=rule
                doc.setdefault('fallbacks',{})[k]=note
                continue
            except UndiscretizedPart as exc:
                doc['variants'].pop(k,None)
                doc['rules'].pop(k,None)
                doc.setdefault('fallbacks',{})[k]=str(exc)
                broken.append(exc)
                continue
            doc['rules'][k]=rule
            doc.get('fallbacks',{}).pop(k,None)
        doc['revision']+=1
    def commit(export_files=()):
        nonlocal path, doc, store
        if save_record and doc.get('draft'):
            path, doc, store = _persist(path,doc,store,save_record,export_files)
        else:
            with ExitStack() as rollback:
                _publish_bundle(export_files)
                for _, published in export_files:
                    rollback.callback(published.unlink, missing_ok=True)
                _atomic(path,doc)
                rollback.pop_all()

    extra = {}
    old_store = store
    with _record_lock(path):
        _check_revision(_info(path),original_doc['revision'])
        if action=='apply':
            commit()
        elif action=='base':
            extra = _export(doc,store,destination,fmt,scope,original=True,publish=commit)
        elif action=='edit':
            extra = _edit_variants(doc,store,edits)
            doc['revision']+=1
            commit()
        else:
            extra = _export(doc,store,destination,fmt,scope)
    if extra.get('preview') and Path(extra['preview']).parent==old_store:
        extra['preview'] = str(store/Path(extra['preview']).name)
    result=describe(path,doc,store,action)
    result.update(extra,scope=scope,elapsed_seconds=time.monotonic()-started)
    return result

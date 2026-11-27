"""Two-stage assembly editing. STEP is read only while creating the base model."""
from collections import Counter
import argparse
from contextlib import contextmanager, ExitStack
import glob
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import uuid
import zipfile

import numpy as np
from . import __version__
from .convert import convert, emit
from .glb import Scene
from .surface_settings import DEFAULT_SURFACE, surface_settings
from .mesh_variants import part_rows
from .output_quality import audit, require_valid_structure
from .simplification import simplify_glb, validate_ratio

SCHEMA = 'forgebridge.parts.v1'
FACE_MODES = ('triangles', 'quads_triangles', 'ngons')
WIRING_MODES = ('quads_triangles', 'ngons')
DEFAULT = {'ratio': 1., 'mode': 'triangles'}


def project_path(output):
    return Path(str(output)+'.forgebridge.json')


def available_output(folder, stem, suffix, *, base=False):
    folder = Path(folder)
    for index in range(sys.maxsize):
        dest = folder/(stem + (f'_{index}' if index else '') + suffix)
        paths = [dest, Path(str(dest)+'.report.json')]
        if base:
            paths += [project_path(dest), Path(str(dest)+'.base.glb'), Path(str(dest)+'.cad')]
        if not any(p.exists() for p in paths):
            return dest


def file_hash(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _record_matches(record, source, stem, suffix):
    """Is this work record the finished CAD record of exactly this source file?"""
    name = record.name
    tail = suffix + '.forgebridge.json'
    if not name.endswith(tail):
        return False
    head = name[:-len(tail)]
    if head != stem and not (head.startswith(stem + '_') and head[len(stem) + 1:].isdigit()):
        return False
    try:
        doc = json.loads(record.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return False
    if doc.get('schema') != 'forgebridge.cad.v2':
        return False
    if os.path.normcase(os.path.abspath(doc.get('source_path') or '')) != \
            os.path.normcase(os.path.abspath(str(source))):
        return False
    # A record written by an older build has no size; the path is then the only
    # evidence. A different size means the STEP itself changed, and reusing the
    # cached parts would silently show the old geometry.
    size = doc.get('source_size')
    if isinstance(size, int) and size > 0 and size != Path(source).stat().st_size:
        return False
    store = doc.get('store')
    if not store or Path(store).name != store:
        return False
    marker = record.parent / store / 'identity'
    try:
        return marker.read_text() == doc['id']
    except (OSError, KeyError):
        return False


def existing_project(folder, source, suffix):
    """The record already saved beside this source file, newest first.

    Importing a model that was worked on before must continue that record
    instead of writing a second copy of the record, the JSON and every cached
    part beside it. ``available_output`` still protects unrelated files.
    """
    folder = Path(folder)
    source = Path(source).resolve()
    if not folder.is_dir():
        return None
    found = []
    for record in folder.glob(glob.escape(source.stem) + '*.forgebridge.json'):
        if _record_matches(record, source, source.stem, suffix):
            found.append(record)
    if not found:
        return None
    found.sort(key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
    return found[0]


def _json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def _publish_new(staged, dest):
    """Publish the completed file beside its temporary file. Never replace user data."""
    try:
        os.link(staged, dest)
    except FileExistsError:
        raise
    except OSError:
        fd = os.open(dest, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600)
        os.close(fd)
        try:
            os.replace(staged, dest)
        except BaseException:
            Path(dest).unlink(missing_ok=True)
            raise


def _publish_bundle(entries):
    # All staged files are on the destination filesystem. An existing member
    # of a bundle causes rollback of only the files created by this attempt.
    with ExitStack() as rollback:
        for src, dest in entries:
            _publish_new(src, dest)
            rollback.callback(Path(dest).unlink, missing_ok=True)
        rollback.pop_all()


@contextmanager
def _record_lock(path):
    directory = Path(tempfile.gettempdir())/'ForgeBridge-record-locks'
    directory.mkdir(exist_ok=True)
    key = hashlib.sha256(os.path.normcase(str(path.resolve())).encode()).hexdigest()
    with (directory/key).open('a+b') as stream:
        stream.seek(0, 2)
        if not stream.tell():
            stream.write(b'0'); stream.flush()
        stream.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            unlock = lambda: (stream.seek(0), msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1))
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            unlock = lambda: fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        try:
            yield
        finally:
            unlock()


def _rows(path):
    scene = Scene(path)
    try:
        return part_rows(scene)
    finally:
        scene.close()


def _read(path):
    doc = json.loads(path.read_text(encoding='utf-8-sig'))
    if doc.get('schema') != SCHEMA:
        raise ValueError('请选择第一步生成的 .forgebridge.json 工作记录。')
    uuid.UUID(doc['id'])
    if not isinstance(doc.get('revision'), int) or not isinstance(doc.get('rules'), dict):
        raise ValueError('工作记录缺少有效的版本或部件设置。')
    for key in ('baseline', 'base_output'):
        name = doc.get(key, '')
        if not name or name != Path(name).name or name in ('.', '..'):
            raise ValueError('工作记录中的基础模型文件名无效。')
    if Path(doc['baseline']).suffix.lower() != '.glb':
        raise ValueError('工作记录的基础网格应为 GLB。')
    return doc


def _check_revision(doc, revision):
    if revision is not None and doc['revision'] != revision:
        raise ValueError('工作记录已由其他窗口更新。请重新打开工作记录，再应用本次设置。')


def _rules(values, rows):
    ids = {str(r['id']) for r in rows if r['mesh'] is not None}
    result = {}
    for node_id, value in values.items():
        if str(node_id) not in ids:
            raise ValueError(f'无效的部件节点 {node_id}。')
        ratio = validate_ratio(value['ratio'])
        if value['mode'] not in FACE_MODES:
            raise ValueError('部件面类型无效。')
        rule = dict(ratio=ratio, mode=value['mode'])
        policy = surface_settings(value)
        if policy != DEFAULT_SURFACE:
            rule.update(zip(('angle_deg','small_mm','rough_deg'), policy))
        if rule != DEFAULT:
            result[str(node_id)] = rule
    return result


class PrimitiveCache:
    def __init__(self, directory):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.hits = self.computed = 0

    def __call__(self, mesh, primitive, ratio, compute):
        identity = hashlib.sha256(repr(ratio).encode('ascii')).hexdigest()
        path = self.directory/f'{mesh}-{primitive}-{identity}.npz'
        if path.is_file():
            try:
                with np.load(path, allow_pickle=False) as data:
                    result = (data['positions'], data['triangles'], data['normals'] if 'normals' in data else None,
                              json.loads(data['record'].tobytes()))
                self.hits += 1
                return result
            except (OSError, KeyError, ValueError, EOFError, zipfile.BadZipFile):
                path.unlink(missing_ok=True)
        p, t, n, record = compute()
        values = dict(positions=p, triangles=t, record=np.frombuffer(json.dumps(record).encode(), dtype='u1'))
        if n is not None:
            values['normals'] = n
        with tempfile.NamedTemporaryFile(dir=self.directory, suffix='.npz', delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            np.savez(tmp_path, **values)
            os.replace(tmp_path, path)
        finally:
            tmp_path.unlink(missing_ok=True)
        self.computed += 1
        return p, t, n, record


def _working(baseline, doc, rules, work):
    rates = {int(i): r['ratio'] for i, r in rules.items() if r['ratio'] < 1.}
    # A wiring mode owns edge flow even at 100%: MoI has no retention control,
    # so those parts still run through the CAD iso-cell tessellator.
    wiring = ({int(i) for i, r in rules.items() if r.get('mode') in WIRING_MODES}
              if doc.get('cad_surfaces') else set())
    counters = dict(computed=0, reused=0, assembly_reused=False)
    if not rates and not wiring:
        return baseline, counters
    nodes = sorted(set(rates) | wiring)
    rates = {i: rates.get(i, 1.) for i in nodes}
    cache_root = Path(work)/doc['id']/(__version__+'-'+doc['baseline_hash'])
    cache_root.mkdir(parents=True, exist_ok=True)
    policies = {i: surface_settings(rules[str(i)]) for i in nodes}
    key = hashlib.sha256(json.dumps([(i,rates[i],policies[i]) for i in nodes]).encode()).hexdigest()
    ready = cache_root/('mesh-'+key+'.glb')
    if ready.is_file():
        counters['assembly_reused'] = True
        return ready, counters
    cache = PrimitiveCache(cache_root/'parts')
    with tempfile.TemporaryDirectory(dir=cache_root, prefix='.forgebridge-') as tmp:
        path = Path(tmp)/'working.glb'
        try:
            os.link(baseline, path)
        except OSError:
            shutil.copyfile(baseline, path)
        simplify_glb(path, emit=emit, node_ratios=rates, cached_primitive=cache,
                     cad_surfaces=doc.get('cad_surfaces'), node_policies=policies,
                     cad_wiring=wiring)
        scene = Scene(path)
        try:
            require_valid_structure(audit(scene))
        finally:
            scene.close()
        os.replace(path, ready)
    counters.update(computed=cache.computed, reused=cache.hits)
    return ready, counters


def _describe(path, doc, base_rows, working, task, started, cache=None):
    rows = _rows(working) if working != path.parent/doc['baseline'] else [dict(r) for r in base_rows]
    original = {r['id']: r for r in base_rows}
    for row in rows:
        old = original[row['id']]
        row['has_cad_surface'] = str(old['mesh']) in doc.get('cad_surfaces', {})
        row['source_triangles'], row['source_vertices'] = old['triangles'], old['vertices']
    return dict(task=task, project=str(path), project_id=doc['id'], revision=doc['revision'],
                import_only='import_source' in doc, source_path=doc.get('import_source'),
                source=doc['source_name'], base_format=Path(doc['base_output']).suffix[1:].upper(),
                output=str(path.parent/doc['base_output']), reference_preview=str(path.parent/doc['baseline']),
                preview=str(working), tree=rows, rules=doc['rules'], nodes=len(rows),
                base_triangles=sum(r['source_triangles'] for r in rows), triangles=sum(r['triangles'] for r in rows),
                vertices=sum(r['vertices'] for r in rows), base_vertices=sum(r['source_vertices'] for r in rows),
                cache=cache or {}, preferred_format=doc['preferred_format'],
                blender_compatible=doc.get('blender_compatible',False), elapsed_seconds=time.monotonic()-started)


def load_model(source, folder, *, up='z'):
    from .cad_workspace import load
    return load(source, folder, up)


def create_base(source, destination, work, *, up='z', blender_compatible=False,
                loaded_record=None, edits=None, output_format=None, final_blender_compatible=None):
    if loaded_record and json.loads(Path(loaded_record).read_text(encoding='utf-8-sig')).get('schema')=='forgebridge.cad.v2':
        from .cad_workspace import process
        return process(loaded_record,action='apply' if edits else 'base',edits=edits,destination=destination,
                       save_record=project_path(destination),output_format=(output_format if edits else Path(destination).suffix[1:].upper()),
                       blender_compatible=final_blender_compatible if edits else blender_compatible)
    started = time.monotonic()
    source, dest = Path(source).resolve(), Path(destination).resolve()
    if dest.suffix.lower() not in ('.glb','.fbx'):
        raise ValueError('基础模型请选择 GLB 或 FBX。')
    dest.parent.mkdir(parents=True, exist_ok=True)
    record = project_path(dest)
    baseline = dest if dest.suffix.lower()=='.glb' else Path(str(dest)+'.base.glb')
    report_path = Path(str(dest)+'.report.json')
    if any(p.exists() for p in (dest,record,baseline,report_path)):
        raise FileExistsError('基础模型或工作记录已存在。请选择新文件名。')
    prepared = None
    cad_surfaces = {}
    project_id = str(uuid.uuid4())
    if loaded_record is not None:
        loaded_record = Path(loaded_record).resolve()
        imported = _read(loaded_record)
        if imported.get('import_source') != str(source):
            raise ValueError('当前预览与源模型不匹配。请重新打开模型。')
        cached = loaded_record.parent / imported['baseline']
        if file_hash(cached) != imported['baseline_hash']:
            raise ValueError('预览缓存已改变。请重新打开模型。')
        prepared = (cached, json.loads((loaded_record.parent / 'import-info.json').read_text(encoding='utf-8')))
        cad_surfaces = imported.get('cad_surfaces', {})
        project_id = imported['id']
    with tempfile.TemporaryDirectory(prefix='.forgebridge-', dir=dest.parent) as tmp:
        folder = Path(tmp)
        emit('workspace', path=str(folder))
        output = folder/dest.name
        result = convert(source, output, work=folder/'preview', up=up, fbx_blender_compatible=blender_compatible,
                         retain_ratio=1., polygon_mode='triangles', notify_done=False,cad_surfaces=cad_surfaces,
                         prepared=prepared)
        raw = Path(result['preview'])
        rows = _rows(raw)
        doc = dict(schema=SCHEMA, id=project_id, revision=int(bool(edits)), source_name=source.name,
                   baseline=baseline.name, base_output=dest.name, baseline_hash=file_hash(raw),
                   preferred_format=output_format or dest.suffix[1:].upper(),
                   blender_compatible=blender_compatible if final_blender_compatible is None else final_blender_compatible,
                   rules=_rules(edits or {}, rows))
        if doc['preferred_format'] not in ('GLB','FBX'):
            raise ValueError('装配格式必须为 GLB 或 FBX。')
        if cad_surfaces:
            doc['cad_surfaces'] = cad_surfaces
        working, cache = _working(raw, doc, doc['rules'], Path(work))
        _check_layouts(working, doc['rules'], {})
        result.update(output=str(dest), preview=str(baseline), reference_preview=str(baseline), project=str(record))
        result['mesh_quality']['source'] = str(baseline)
        _json(folder/'base-report.json', result)
        _json(folder/'record.json', doc)
        entries = [(output,dest), (folder/'base-report.json',report_path)]
        if baseline != dest:
            entries.append((raw,baseline))
        entries.append((folder/'record.json',record))
        _publish_bundle(entries)
    return _describe(record, doc, rows, baseline if working == raw else working,
                     'apply' if edits else 'base', started, cache)


def _check_layouts(working, rules, previous):
    choices = {int(i): r['mode'] for i, r in rules.items()
               if r['mode'] != 'triangles' and previous.get(i) != r}
    if not choices:
        return
    from .topology import build_topology
    scene = Scene(working)
    checked = set()
    try:
        for i, mode in choices.items():
            key = scene.nodes[i]['mesh'], mode
            if key in checked:
                continue
            checked.add(key)
            primitives = scene.data['meshes'][scene.nodes[i]['mesh']]['primitives']
            for j,(pos,tri,normal,_) in enumerate(scene.primitives(i)):
                build_topology(pos,normal,tri,mode,
                               cad_runs=primitives[j].get('extras',{}).get('forgebridgeCadRuns'))
    finally:
        scene.close()


def process_record(record, work, *, action='open', revision=None, edits=None, destination=None,
                   output_format=None, blender_compatible=None, reset=False):
    import json
    if json.loads(Path(record).read_text(encoding='utf-8-sig')).get('schema') == 'forgebridge.cad.v2':
        from .cad_workspace import process
        return process(record, action=action, revision=revision, edits=edits, destination=destination,
                       output_format=output_format, blender_compatible=blender_compatible,reset=reset)
    started = time.monotonic()
    path = Path(record).resolve()
    doc = _read(path)
    _check_revision(doc, revision)
    baseline = path.parent/doc['baseline']
    if not baseline.is_file() or file_hash(baseline) != doc['baseline_hash']:
        raise ValueError('基础网格缺失或内容已改变。请将匹配的基础网格和工作记录放回同一目录。')
    if action not in ('open','apply','export'):
        raise ValueError('工作记录操作无效。')
    fmt = output_format or doc['preferred_format']
    if fmt not in ('GLB','FBX'):
        raise ValueError('装配格式必须为 GLB 或 FBX。')
    rows = _rows(baseline)
    rules = _rules(doc['rules'],rows)
    if action == 'apply':
        if not edits:
            raise ValueError('请先勾选需要处理的部件。')
        merged = rules.copy()
        merged.update({str(i): value for i, value in edits.items()})
        rules = _rules(merged, rows)
    elif edits:
        raise ValueError('应用部件设置后再导出。')
    emit('progress', percent=26, message='读取基础网格与部件设置')
    working, cache = _working(baseline, doc, rules, Path(work))
    changed = dict(doc, rules=rules, preferred_format=fmt)
    if action == 'apply':
        _check_layouts(working, rules, doc['rules'])
        changed['revision'] += 1
    if blender_compatible is not None:
        changed['blender_compatible'] = bool(blender_compatible)
    result = _describe(path, changed, rows, working, action, started, cache)
    if action == 'apply':
        with _record_lock(path):
            _check_revision(_read(path), doc['revision'])
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.forgebridge-', suffix='.json', delete=False) as fp:
                temp = Path(fp.name)
            try:
                _json(temp, changed)
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
    elif action == 'export':
        dest = Path(destination).resolve()
        if dest.suffix.lower() != '.'+fmt.lower():
            raise ValueError('最终文件后缀与所选格式不一致。')
        report = Path(str(dest)+'.report.json')
        if dest in (baseline, path.parent/doc['base_output']) or dest.exists() or report.exists():
            raise FileExistsError('导出需要新文件名，基础文件和现有结果会保留。')
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.forgebridge-', dir=dest.parent) as tmp:
            folder = Path(tmp)
            emit('workspace', path=str(folder))
            emit('progress', percent=90, message='写入整套装配')
            output = folder/dest.name
            if fmt == 'FBX':
                from .fbx import export
                scene = Scene(working)
                try:
                    layouts = {int(i):r['mode'] for i,r in rules.items() if r['mode'] != 'triangles'}
                    fbx = export(scene, output, node_modes=layouts, blender_compatible=result['blender_compatible'])
                finally:
                    scene.close()
                for row in result['tree']:
                    mesh = fbx['node_meshes'].get(row['id'])
                    if mesh is not None:
                        row['file_counts'] = fbx['mesh_counts'][mesh]
            else:
                shutil.copyfile(working, output)
                for row in result['tree']:
                    if row['mesh'] is not None:
                        n = row['triangles']
                        row['file_counts'] = dict(triangles=n,quads=0,ngons=0,polygons=n,engine_triangles=n,vertices=row['vertices'],side_histogram={'3':n})
            result['file_counts'] = {key:sum(r.get('file_counts',{}).get(key,0) for r in result['tree'])
                                     for key in ('triangles','quads','ngons','polygons','engine_triangles','vertices')}
            histogram=Counter()
            for row in result['tree']:
                if 'file_counts' in row:histogram.update(row['file_counts']['side_histogram'])
            result['file_counts']['side_histogram']=dict(histogram)
            result.update(output=str(dest),output_bytes=output.stat().st_size, elapsed_seconds=time.monotonic()-started)
            public = dict(result)
            public.pop('preview')
            public.update(counts_scope='scene node occurrences', record_revision=doc['revision'])
            _json(folder/'report.json',public)
            with _record_lock(path):
                _check_revision(_read(path), doc['revision'])
                _publish_bundle([(output,dest),(folder/'report.json',report)])
    result['elapsed_seconds'] = time.monotonic()-started
    return result


def main():
    parser = argparse.ArgumentParser(description='STP转换器 分步转换与部件处理')
    sub = parser.add_subparsers(dest='command', required=True)
    load = sub.add_parser('load'); load.add_argument('source'); load.add_argument('folder')
    load.add_argument('--up', choices=('y','z'), default='z')
    commit = sub.add_parser('commit'); commit.add_argument('record', type=Path); commit.add_argument('destination')
    commit.add_argument('--work', required=True); commit.add_argument('--request', type=Path)
    commit.add_argument('--fbx-blender-compatible', action='store_true')
    base = sub.add_parser('base');base.add_argument('source');base.add_argument('destination')
    base.add_argument('--up',choices=('y','z'),default='z');base.add_argument('--fbx-blender-compatible',action='store_true')
    for name in ('open','apply','export','edit'):
        cmd = sub.add_parser(name)
        cmd.add_argument('record')
        cmd.add_argument('--request',type=Path)
        cmd.add_argument('--work',required=True)
        if name=='export':cmd.add_argument('destination')
    base.add_argument('--work',required=True)
    args = parser.parse_args()
    try:
        if args.command=='load':
            result = load_model(args.source, args.folder, up=args.up)
        elif args.command=='commit':
            record = args.record.resolve()
            doc = json.loads(record.read_text(encoding='utf-8-sig'))
            opts = json.loads(args.request.read_text(encoding='utf-8')) if args.request else {}
            _check_revision(doc, opts.get('revision'))
            if doc.get('schema')=='forgebridge.cad.v2':
                from .cad_workspace import process
                applying=bool(opts.get('edits'))
                result=process(record,action='apply' if applying else 'base',edits=opts.get('edits'),
                               destination=args.destination, save_record=project_path(args.destination),
                               revision=opts.get('revision'),reset=opts.get('reset',False),
                               output_format=opts.get('output_format') if applying else args.destination.suffix[1:].upper(),
                               blender_compatible=opts.get('blender_compatible',args.fbx_blender_compatible))
            else:
                result = create_base(doc['import_source'], args.destination, args.work, loaded_record=record,
                                     blender_compatible=args.fbx_blender_compatible, edits=opts.get('edits'),
                                     output_format=opts.get('output_format'), final_blender_compatible=opts.get('blender_compatible'))
        elif args.command=='base':
            result=create_base(args.source,args.destination,args.work,up=args.up,blender_compatible=args.fbx_blender_compatible)
        else:
            opts=json.loads(args.request.read_text(encoding='utf-8')) if args.request else {}
            result=process_record(args.record,args.work,action=args.command,destination=getattr(args,'destination',None),**opts)
        emit('done',result=result)
    except Exception as exc:
        emit('error',message=str(exc));return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

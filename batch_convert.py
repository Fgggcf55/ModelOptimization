"""Freeze product code and bind each conversion result to source/output hashes."""
import argparse, hashlib, json, os, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
def sha256(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()

def freeze_app():
    contents={p.name:p.read_bytes() for p in sorted((ROOT/'app/forgebridge').glob('*.py'))}
    hashes={n:hashlib.sha256(b).hexdigest() for n,b in contents.items()}
    build=hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()
    folder=ROOT/'snapshots'/build/'app/forgebridge'; folder.mkdir(parents=True,exist_ok=True)
    for name,data in contents.items():
        p=folder/name
        if p.exists():
            if p.read_bytes()!=data: raise RuntimeError('Immutable snapshot mismatch: '+name)
        else: p.write_bytes(data)
    return folder.parent,build,hashes

def validate_existing(source,dest,report,build,source_hash,options=None):
    if not dest.exists() and not report.exists(): return None
    if not dest.is_file() or not report.is_file():
        raise RuntimeError('Incomplete prior output; inspect it or choose a new output directory: '+str(dest))
    data=json.loads(report.read_text(encoding='utf-8'))
    if data.get('validation_build_sha256')!=build or data.get('source_sha256')!=source_hash or data.get('output_sha256')!=sha256(dest) or (options is not None and data.get('conversion_options')!=options):
        raise RuntimeError('Existing output is not proven to match this build/source; no overwrite: '+str(dest))
    return data

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('output_directory')
    parser.add_argument('sources',nargs='+')
    parser.add_argument('--format',choices=('glb','fbx'),default='glb')
    parser.add_argument('--polygon-mode',choices=('triangles','quads_triangles','quads'),default='triangles')
    parser.add_argument('--linear',type=float,default=0.1)
    parser.add_argument('--angle',type=float,default=12.0)
    # The CAD path is only entered when a reduction is asked for (`simplification.py`
    # requires reduce_mesh and rate < 1), and the CLI had no way to ask, so every
    # command-line conversion went straight to the mesh and the paving switches could
    # not be exercised here (round 132).
    parser.add_argument('--ratio',type=float,default=None)
    # The retained mesh's sampling step.  Left unset it follows the ratio, which moves the
    # density with the target; a fixed step is what the Moi comparison tables quote (12
    # degrees), and `forgebridge.convert` already accepts it.
    parser.add_argument('--surface-angle',type=float,default=None)
    parser.add_argument('--fbx-blender-compatible',action='store_true')
    args=parser.parse_args()
    if args.fbx_blender_compatible and args.format!='fbx':parser.error('--fbx-blender-compatible requires --format fbx')
    if args.polygon_mode!='triangles' and args.format!='fbx':parser.error('四边面模式要求 --format fbx；GLB 只支持三角面')
    import math
    if not math.isfinite(args.linear) or args.linear<=0:parser.error('--linear 必须为正有限数')
    if not math.isfinite(args.angle) or not 0<args.angle<180:parser.error('--angle 必须在 0 与 180 度之间')
    options={'format':args.format,'fbx_blender_compatible':args.fbx_blender_compatible,'polygon_mode':args.polygon_mode,'linear':args.linear,'angle':args.angle}
    if args.ratio is not None:
        if not 0<args.ratio<=1:parser.error('--ratio must be in (0, 1]')
        options['ratio']=args.ratio
    if args.surface_angle is not None:
        if not math.isfinite(args.surface_angle) or not 0<args.surface_angle<180:parser.error('--surface-angle 必须在 0 与 180 度之间')
        options['surface_angle']=args.surface_angle
    output=Path(args.output_directory)
    if not output.is_absolute():output=ROOT/output
    output.mkdir(parents=True,exist_ok=True)
    app,build,code_hash=freeze_app()
    env=os.environ.copy();env['PYTHONPATH']=str(app)+os.pathsep+str(ROOT/'.deps')
    env['PYTHONDONTWRITEBYTECODE']='1'
    sources=[]
    for text in args.sources:
        p=Path(text)
        if not p.is_file():p=ROOT/'models'/text
        if not p.is_file():raise FileNotFoundError(text)
        sources.append(p.resolve())
    if len({p.stem for p in sources})!=len(sources): raise ValueError('Duplicate source basenames; separate output directories required')
    records=[];batch={'build_sha256':build,'source_code_sha256':code_hash,'format':args.format,'conversion_options':options,'state':'running','records':records}
    status=output/'batch-status.json'
    def save():
        temporary=status.with_suffix('.json.tmp')
        temporary.write_text(json.dumps(batch,ensure_ascii=False,indent=2))
        os.replace(temporary,status)
    save()
    for source in sources:
        dest=output/(source.stem+'.'+args.format);report=output/(source.stem+'.json')
        source_hash=sha256(source)
        try: previous=validate_existing(source,dest,report,build,source_hash,options)
        except Exception as exc:
            batch['state']='blocked_existing_mismatch';batch['error']=str(exc);save();raise
        if previous:
            records.append({'source':str(source),'source_sha256':source_hash,'output':str(dest),'output_sha256':previous['output_sha256'],'state':'verified_reuse','returncode':0})
            save();print('VERIFIED_EXISTING '+source.stem,flush=True);continue
        log=output/(source.stem+'.log')
        command=[sys.executable,'-m','forgebridge.convert',str(source),str(dest),'--report',str(report),'--work',str(output/(source.stem+'-preview'))]
        command+=['--polygon-mode',args.polygon_mode,'--linear',str(args.linear),'--angle',str(args.angle)]
        # `simplification.py` enters the CAD path only when a reduction is asked for, and the
        # converter's own entry point for that is `--retain-ratio`; storing the option without
        # forwarding it left every CLI conversion on the plain mesh path (rounds 131-133).
        if args.ratio is not None:command+=['--retain-ratio',str(args.ratio)]
        if args.surface_angle is not None:command+=['--surface-angle',str(args.surface_angle)]
        if args.fbx_blender_compatible:command+=['--fbx-blender-compatible']
        if os.environ.get('FORGEBRIDGE_QA_DIAGNOSTICS')=='1':
            command+=['--diagnostics',str(output/(source.stem+'-diagnostics'))]
        record={'source':str(source),'source_sha256':source_hash,'output':str(dest),'report':str(report),'log':str(log),'state':'running','command':command}
        records.append(record);save();started=time.monotonic()
        with log.open('w') as stream:
            result=subprocess.run(command,env=env,stdout=stream,stderr=subprocess.STDOUT)
        record.update(returncode=result.returncode,seconds=time.monotonic()-started,state='failed')
        if result.returncode==0 and dest.is_file() and report.is_file():
            data=json.loads(report.read_text(encoding='utf-8'))
            data.update(conversion_options=options,validation_build_sha256=build,source_code_sha256=code_hash,source_sha256=source_hash,output_sha256=sha256(dest))
            # The report is UTF-8 from the converter; writing it back with the locale
            # encoding turned every Chinese path into an undecodable file (round 130 saw
            # this as a "decode error in the summary", but the sidecar itself was damaged).
            report.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
            record.update(state='completed',output_sha256=data['output_sha256'])
        # ASCII escapes keep this line printable when the console is a legacy code page.
        save();print(json.dumps(record,ensure_ascii=True),flush=True)
    batch['state']='completed' if all(r['returncode']==0 and r['state']!='failed' for r in records) else 'failed'
    save()
    return int(batch['state']!='completed')

if __name__=='__main__':sys.exit(main())

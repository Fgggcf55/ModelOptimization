import sys, json, base64, zlib
sys.path.insert(0, 'app')
from pathlib import Path
HERE = Path('tests/_scratch')
from forgebridge.cad_source import baseline
b = baseline(Path('tests/runs/hull4/out/USSnathonjames01assem.glb.cad/11.xbf'),
             HERE/'_out/probe11.glb', None, lambda *a, **k: None)
raw = zlib.decompress(base64.b64decode(b['surfaces']['0']))
print('raw bytes', len(raw))
d = json.loads(raw)
print('type', type(d))
if isinstance(d, dict):
    for k in list(d)[:8]:
        print(' ', k, type(d[k]).__name__, str(d[k])[:160])
elif isinstance(d, list):
    print('len', len(d))
    print(json.dumps(d[0])[:600])

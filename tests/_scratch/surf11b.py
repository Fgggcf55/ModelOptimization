import sys, json
sys.path.insert(0, 'app')
from pathlib import Path
HERE = Path('tests/_scratch')
from forgebridge.cad_source import baseline
b = baseline(Path('tests/runs/hull4/out/USSnathonjames01assem.glb.cad/11.xbf'),
             HERE/'_out/probe11.glb', None, lambda *a, **k: None)
s = b['surfaces']
v = s['0']
print('len', len(v))
print(v[:400])
try:
    d = json.loads(v)
    print('json type', type(d), list(d)[:6] if isinstance(d, dict) else len(d))
    if isinstance(d, dict):
        for k in list(d)[:4]:
            print(' ', k, type(d[k]).__name__, str(d[k])[:200])
except Exception as e:
    print('not json', e)

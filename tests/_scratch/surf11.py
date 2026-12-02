import sys, json, numpy as np
sys.path.insert(0, 'app')
from pathlib import Path
HERE = Path('tests/_scratch')
from forgebridge.cad_source import baseline
b = baseline(Path('tests/runs/hull4/out/USSnathonjames01assem.glb.cad/11.xbf'),
             HERE/'_out/probe11.glb', None, lambda *a, **k: None)
s = b['surfaces']
print('surfaces', type(s), len(s))
k0 = next(iter(s))
v0 = s[k0]
print('key', repr(k0), type(v0))
if isinstance(v0, dict):
    for kk, vv in v0.items():
        print(' ', kk, type(vv).__name__, getattr(vv, 'shape', '') if hasattr(vv,'shape') else (len(vv) if hasattr(vv,'__len__') else vv))

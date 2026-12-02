"""Scratch: 走产品路径 part_variant，看多材质件现在能不能铺出多边面。

    python tests/_scratch/variant11.py 11 1.0 ngons
"""
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 11
    ratio = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
    mode = sys.argv[3] if len(sys.argv) > 3 else "ngons"
    from forgebridge.cad_workspace import part_variant

    work = Path(tempfile.mkdtemp(prefix=f"v{ident}-"))
    shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
    row = dict(definition=ident, name=f"def{ident}", color=None, reference_span=1.0)
    rule = dict(ratio=ratio, mode=mode)
    scope = dict(reused=0, computed=0, cad_definitions_read=[])
    t0 = time.perf_counter()
    result = part_variant(work, row, rule, scope)
    print(f"{time.perf_counter()-t0:.1f}s")
    for k in ("source_triangles", "triangles", "vertices", "surface_parameters", "cad_fallback", "pave_skipped"):
        v = result.get(k)
        if isinstance(v, str):
            v = v[:160]
        print(k, "=", v)
    print("scope", scope)


if __name__ == "__main__":
    main()

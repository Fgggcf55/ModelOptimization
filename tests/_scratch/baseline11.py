"""Scratch: 走完整 baseline，看多材质件能不能拿到 CAD 曲面。

    python tests/_scratch/baseline11.py 11
"""
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    want = int(sys.argv[1]) if len(sys.argv) > 1 else 11
    from forgebridge.cad_source import baseline
    out = HERE / "_out" / f"baseline{want}.glb"
    out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    b = baseline(STORE / f"{want}.xbf", out, None, lambda *a, **k: None)
    print(f"{time.perf_counter()-t0:.1f}s")
    print("node", b["node"], "triangles", b["triangles"], "vertices", b["vertices"])
    print("surfaces", len(b["surfaces"]), {k: type(v).__name__ for k, v in b["surfaces"].items()})
    for k, v in list(b["surfaces"].items())[:3]:
        print(k, {kk: (len(vv) if hasattr(vv, "__len__") else vv) for kk, vv in v.items()} if isinstance(v, dict) else v)


if __name__ == "__main__":
    main()

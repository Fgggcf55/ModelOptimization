"""Scratch: 直接对 .xbf 跑 baseline，看 surfaces 绑不绑得上、差多少。

    python tests/_scratch/baseline_probe.py 11
"""
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    want = sys.argv[1] if len(sys.argv) > 1 else "11"
    from forgebridge import cad_source

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "part.glb"
        b = cad_source.baseline(STORE / f"{want}.xbf", out, None, lambda *a, **k: None,
                                name="probe")
        print("triangles", b["triangles"], "vertices", b["vertices"],
              "surfaces", len(b["surfaces"]))
        print("keys", list(b["surfaces"])[:4])


if __name__ == "__main__":
    main()

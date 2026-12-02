"""Survey several archived definitions: does the CAD cell path take them now?

    python tests/_scratch/hull4_survey.py 4 5 9 10 24 25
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


def one(ident, ratio, mode):
    from forgebridge.cad_workspace import part_variant

    work = Path(tempfile.mkdtemp(prefix=f"v{ident}-"))
    shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
    row = dict(definition=ident, name=f"def{ident}", color=None, reference_span=1.0)
    scope = dict(reused=0, computed=0, cad_definitions_read=[])
    start = time.perf_counter()
    result = part_variant(work, row, dict(ratio=ratio, mode=mode), scope)
    got = result.get("triangles") or 0
    src = result.get("source_triangles") or 0
    why = result.get("cad_fallback") or ""
    skipped = result.get("pave_skipped") or ""
    route = "cad" if result.get("surface_parameters") else ("fallback" if why else "mesh")
    print(
        "def %-3d %-8s %6d -> %6d  %5.1fs  %s%s"
        % (ident, route, src, got, time.perf_counter() - start,
           why[:90], (" | %s" % skipped[:60]) if skipped else ""),
        flush=True,
    )


def main():
    ratio = 1.0
    mode = "ngons"
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    for ident in args:
        try:
            one(int(ident), ratio, mode)
        except Exception as exc:                      # noqa: BLE001
            import traceback
            print("def %-3s crashed %s: %s" % (ident, type(exc).__name__, str(exc)[:160]),
                  flush=True)
            traceback.print_exc()
    return 0


if __name__ == "__main__":
    sys.exit(main())

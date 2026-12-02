"""Scratch: 多材质零件能不能走 CAD 等参网格（MoI 那套 cells）。

    python tests/_scratch/cells_probe.py 11 [ratio] [angle]

读 .xbf → 网格化 → 取 candidate → 把 glb 的 5 个 primitive 拼成一整块 → tessellate。
"""
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    want = sys.argv[1] if len(sys.argv) > 1 else "11"
    ratio = float(sys.argv[2]) if len(sys.argv) > 2 else 0.01
    angle = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
    import numpy as np
    from forgebridge.cad_source import read_definition, shape_roots
    from forgebridge.meshing import mesh_document
    from forgebridge import cad_cells as C
    from forgebridge.glb import Scene
    from forgebridge.surface_settings import surface_settings
    from OCP.RWGltf import RWGltf_CafWriter
    from OCP.TColStd import TColStd_IndexedDataMapOfStringString
    from OCP.Message import Message_ProgressRange
    from OCP.TCollection import TCollection_AsciiString
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from forgebridge.glb import normalize_axes

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "part.glb"
        doc, label = read_definition(STORE / f"{want}.xbf")
        XCAFDoc_DocumentTool.SetLengthUnit_s(doc, .001)
        tool, roots = shape_roots(doc)
        cands = {}
        t0 = time.perf_counter()
        info = mesh_document(tool, roots, .1, 12., lambda *a, **k: None, cad_candidates=cands)
        print("mesh %.1fs faces %s missing %s" % (time.perf_counter() - t0,
                                                  info['unique_cad_faces'], info['missing_faces']))
        writer = RWGltf_CafWriter(TCollection_AsciiString(str(out)), True)
        writer.SetMergeFaces(True)
        writer.Perform(doc, TColStd_IndexedDataMapOfStringString(), Message_ProgressRange())
        normalize_axes(str(out), 'y')
        scene = Scene(str(out))
        try:
            pos, tri, bounds = [], [], []
            base = 0
            for node in scene.data['nodes']:
                if 'mesh' not in node:
                    continue
                for p in scene.data['meshes'][node['mesh']]['primitives']:
                    q = scene.accessor(p['attributes']['POSITION'])
                    idx = scene.accessor(p['indices']).astype(np.int64).reshape(-1, 3) + base
                    pos.append(q)
                    tri.append(idx)
                    base += len(q)
            pos = np.vstack(pos)
            tri = np.vstack(tri).astype(np.int64)
        finally:
            scene.close()
        print("combined pos", len(pos), "tri", len(tri), "candidates", {k: len(v) for k, v in cands.items()})

        model = None
        for group in cands.values():
            for data in group.values():
                model = data
                break
        if not model:
            print("no candidate")
            return
        encoded = model
        settings = (angle, 0., 35.)
        t0 = time.perf_counter()
        try:
            p, t, n, params = C.tessellate(encoded, pos.astype(np.float32), tri, ratio, settings)
            print("cells %.1fs -> %d triangles %d verts" % (time.perf_counter() - t0, len(t), len(p)))
            print("params", params.get('cad_parameters'))
        except Exception as exc:  # noqa: BLE001
            print("tessellate failed %.1fs: %s: %s" % (time.perf_counter() - t0, type(exc).__name__, exc))


if __name__ == "__main__":
    main()

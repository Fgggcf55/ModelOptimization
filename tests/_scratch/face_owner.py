"""Try: paved plane vertices are shared within one CAD face only.

    python tests/_scratch/face_owner.py 8
"""
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    from forgebridge import cad_cells
    from forgebridge import cad_workspace  # noqa: F401
    from forgebridge.cad_cells import _coordinate_key

    original = cad_cells._append_face
    counter = {"owner": 0}

    def owned(p, t, n, loops, keys, smooth, ps, ns, seams, share=False):
        owner = counter["owner"]
        counter["owner"] += 1

        class Wrapper:
            pass

        # Re-implement the share branch with the face index in the identity.
        boundary = {}
        for loop in loops:
            for edge, _ in loop:
                for xyz, identity in keys[edge]:
                    if xyz in boundary and boundary[xyz] != identity:
                        boundary[xyz] = None
                    else:
                        boundary[xyz] = identity
        remap = []
        for xyz, normal in zip(p, n):
            identity = boundary.get(_coordinate_key(xyz))
            if identity is None and share:
                identity = (owner, _coordinate_key(xyz))
            group = smooth.setdefault(identity, []) if identity is not None else []
            index = next((i for i in group if np.dot(normal, ns[i]) >= 1.0 - 1e-12), None)
            if index is None:
                index = len(ps)
                if group:
                    seams.append([index, group[0]])
                ps.append(ps[group[0]] if group else xyz)
                ns.append(normal)
                group.append(index)
            remap.append(index)
        return np.asarray(remap, dtype=np.int64)[t]

    cad_cells._append_face = owned
    grab = {}
    real_agree = cad_cells._connectivity_agrees

    def spy(source, triangles, p, t, angle=12.0):
        grab["stats"] = (cad_cells._mesh_stats(np.asarray(p), np.asarray(t)),
                         cad_cells._mesh_stats(source, triangles))
        grab["p"], grab["t"] = np.asarray(p), np.asarray(t)
        return real_agree(source, triangles, p, t, angle)

    cad_cells._connectivity_agrees = spy
    from forgebridge.cad_workspace import part_variant

    work = Path(tempfile.mkdtemp(prefix=f"o{ident}-"))
    shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
    row = dict(definition=ident, name=f"def{ident}", color=None, reference_span=1.0)
    scope = dict(reused=0, computed=0, cad_definitions_read=[])
    result = part_variant(work, row, dict(ratio=1.0, mode="ngons"), scope)
    print("route", "cad" if result.get("surface_parameters") else "fallback",
          result.get("triangles"), "/", result.get("source_triangles"),
          "why", (result.get("cad_fallback") or "")[:100])
    if "stats" in grab:
        mine, theirs = grab["stats"]
        print("mine", {k: mine[k] for k in ("v", "e", "f", "open", "manifold", "nonmanifold", "euler")})
        print("theirs", {k: theirs[k] for k in ("v", "e", "f", "open", "manifold", "nonmanifold", "euler")})
    return 0


if __name__ == "__main__":
    sys.exit(main())

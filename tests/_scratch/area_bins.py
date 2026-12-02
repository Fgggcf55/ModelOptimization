"""Where does our paved area exceed the source's?  Bin both meshes and compare."""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))


def area_of(p, t):
    c = np.asarray(p, dtype=float)[np.asarray(t)]
    n = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])
    return 0.5 * np.linalg.norm(n, axis=1), c.mean(axis=1)


def main():
    from forgebridge import cad_cells
    grab = {}

    def fake(source, triangles, p, t, angle=12.0):
        grab.update(p=np.asarray(p, dtype=float), t=np.asarray(t),
                    src=np.asarray(source, dtype=float), st=np.asarray(triangles))
        return False, "measure only"

    cad_cells._connectivity_agrees = fake
    import shutil, tempfile
    from forgebridge.cad_workspace import part_variant
    STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    work = Path(tempfile.mkdtemp(prefix=f"a{ident}-"))
    shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
    part_variant(work, dict(definition=ident, name="d", color=None, reference_span=1.0),
                 dict(ratio=1.0, mode="ngons"), dict(reused=0, computed=0, cad_definitions_read=[]))
    a1, c1 = area_of(grab["p"], grab["t"])
    a2, c2 = area_of(grab["src"], grab["st"])
    lo = np.minimum(c1.min(0), c2.min(0)); hi = np.maximum(c1.max(0), c2.max(0))
    bins = 16
    idx1 = np.clip(((c1 - lo) / np.maximum(hi - lo, 1e-9) * bins).astype(int), 0, bins - 1)
    idx2 = np.clip(((c2 - lo) / np.maximum(hi - lo, 1e-9) * bins).astype(int), 0, bins - 1)
    def table(idx, area):
        out = np.zeros((bins, bins, bins))
        np.add.at(out, (idx[:, 0], idx[:, 1], idx[:, 2]), area)
        return out
    A, B = table(idx1, a1), table(idx2, a2)
    d = (A - B).ravel()
    order = np.argsort(-np.abs(d))
    print("mine %.4f theirs %.4f  diff %.4f (%.3f%%)" % (a1.sum(), a2.sum(), d.sum(), 100 * d.sum() / a2.sum()))
    print("floor a->b/c/d: %.4f" % d[:0].sum() if False else "")
    print("largest bins (index, mine, theirs, diff, box origin):")
    for k in order[:10]:
        i, j, l = np.unravel_index(k, A.shape)
        org = lo + np.array([i, j, l]) / bins * (hi - lo)
        size = (hi - lo) / bins
        print("  %6.4f vs %6.4f  d=%+.4f  at %s size %s" % (
            A[i, j, l], B[i, j, l], d[k], np.array2string(org, precision=2),
            np.array2string(size, precision=3)))
    print("positive total %.4f negative %.4f" % (d[d > 0].sum(), d[d < 0].sum()))
    return 0


if __name__ == "__main__":
    sys.exit(main())

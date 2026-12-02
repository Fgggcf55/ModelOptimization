"""T22 - 重建网格与源三角化「连通性一致」的判据。

这条判据原来是一个精确四元组比较（片数、V−E+F、三度边数、是否有开边）。
它只在重建细到能逐个三角面复现源网格时成立；一旦铺格，我方按面各自三角化、
只在共享采样点处相连，V−E+F 和开边集合度量的都是缝合约定，不是曲面。
机器枪件上源是 245,010 面 / 37,034 条开边，我方是 96,002 面 / 24,110 条，
精确相等永远不可能达到。

这里钉住新判据的六种判断，用的是两张 1x1 的方格拼成的 4 三角面小片：

1. 一样 → 通过；
2. 少一个三角面（面积少 25%）→ 不通过（表面积是缝合动不了的量）；
3. 少一整格（面积少一半）→ 不通过；
4. 多出一张远离的片 → 不通过（片数不同）；
5. 多一个零面积薄片压在已有二度边上 → 不因三度边被拦（零厚度鳍，模型里就有，
   小网格上仍会以开边数显形）；
6. 两条不同边上各一个 → 不通过（裂缝是成百条，不是两条）。
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "app"))

import numpy as np                          # noqa: E402

import fblib as fb                          # noqa: E402
from forgebridge.cad_cells import _connectivity_agrees, _mesh_stats  # noqa: E402


def strip():
    """Two 1x1 quads, four triangles, six vertices, in the export frame."""
    p = np.array(
        [
            [0.0, 0.0, 0.0],    # 0  v00
            [1.0, 0.0, 0.0],    # 1  v10
            [2.0, 0.0, 0.0],    # 2  v20
            [0.0, 1.0, 0.0],    # 3  v01
            [1.0, 1.0, 0.0],    # 4  v11
            [2.0, 1.0, 0.0],    # 5  v21
        ],
        dtype=float,
    )
    t = np.array(
        [
            [0, 1, 4],
            [0, 4, 3],
            [1, 2, 5],
            [1, 5, 4],
        ],
        dtype=np.int64,
    )
    return p, t


def main():
    p, t = strip()
    S = fb.Suite("t22", "重建网格与源三角化的连通性判据")

    st = _mesh_stats(p, t)
    S.eq("strip.faces", st["f"], 4)
    S.eq("strip.sheets", st["components"], 1)
    S.eq("strip.open_edges", st["open"], 6)
    S.eq("strip.residue", st["euler"], 1)
    S.check("strip.area", abs(st["area"] - 2.0) < 1e-12, st["area"])

    ok, why = _connectivity_agrees(p, t, p, t)
    S.check("same.agrees", ok, why)

    cut = t[:3]
    ok, why = _connectivity_agrees(p, t, p[cut.ravel()], cut)
    S.check("lost_triangle.refused", not ok, why)
    S.eq("lost_triangle.reason", why.split()[0], "area")

    half = t[:2]
    ok, why = _connectivity_agrees(p, t, p[half.ravel()], half)
    S.check("lost_cell.refused", not ok, why)

    far = np.vstack((p, [[10.0, 0.0, 0.0], [11.0, 0.0, 0.0], [10.0, 1.0, 0.0]]))
    extra = np.vstack((t, [[6, 7, 8]]))
    ok, why = _connectivity_agrees(p, t, far, extra)
    S.check("extra_sheet.refused", not ok, why)
    S.eq("extra_sheet.reason", why.split()[0], "sheets")

    # A flap sits on an edge that already has two users and adds no area: a
    # zero-thickness fin, which the source model can legitimately contain.
    one = np.vstack((p, [[1.0, 0.5, 0.0]]))
    fin = np.vstack((t, [[1, 4, 6]]))
    ok, why = _connectivity_agrees(p, t, one, fin)
    S.eq("one_fin.nonmanifold", _mesh_stats(one, fin)["nonmanifold"], 1)
    S.check("one_fin.pinch_allowed", why.split()[0] != "edges", why)

    two = np.vstack((one, [[1.5, 0.5, 0.0]]))
    fins = np.vstack((fin, [[1, 5, 7]]))
    S.eq("two_fins.nonmanifold", _mesh_stats(two, fins)["nonmanifold"], 2)
    ok, why = _connectivity_agrees(p, t, two, fins)
    S.check("two_fins.refused", not ok, why)
    S.eq("two_fins.reason", why.split()[0], "edges")

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

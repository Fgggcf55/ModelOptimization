"""T20 - 塌成一点的 CAD 边不把整件零件赶去密三角面。

真实船体外板里有一条长度 2.3e-12 mm 的 BSpline 边：它在 CAD 里就是一个点。
旧代码用等弧长取样去分这条边，取样必然 NotDone，异常一路上抛，`tessellate`
失败，整件零件退回三角面减面 —— 屏幕上就是 245k 个三角面的乱线框，而 MoI
在同一件上是 390 个多边面。

这里钉住三件事：
1. `_curve_count` 对零长度曲线只给 1 段，不再把 n 翻到 262144；
2. `_parameters` 对零长度曲线给等参数点，不抛异常；
3. `_turn` 遇到零切线（退化端点的导数）不再整件失败。

另外一个正常圆要照旧：这两条守卫不能把正常几何也改成 1 段。
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "app"))

import fblib as fb                          # noqa: E402
from forgebridge import cad_cells as C      # noqa: E402

S = fb.Suite("t20", "塌成一点的 CAD 边不拖垮等参网格")


def collapsed_bspline():
    """A degree-2 BSpline whose three poles are the same point."""
    from OCP.Geom import Geom_BSplineCurve
    from OCP.gp import gp_Pnt
    from OCP.TColgp import TColgp_Array1OfPnt
    from OCP.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal

    poles = TColgp_Array1OfPnt(1, 3)
    for i in range(1, 4):
        poles.SetValue(i, gp_Pnt(5.0, -2.0, 1.0))
    knots = TColStd_Array1OfReal(1, 2)
    knots.SetValue(1, 0.0)
    knots.SetValue(2, 1.0)
    mults = TColStd_Array1OfInteger(1, 2)
    mults.SetValue(1, 3)
    mults.SetValue(2, 3)
    return Geom_BSplineCurve(poles, knots, mults, 2)


def main():
    from OCP.Geom import Geom_Circle
    from OCP.GeomAdaptor import GeomAdaptor_Curve
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

    flat = GeomAdaptor_Curve(collapsed_bspline())
    S.check("collapsed.length_is_zero",
            abs(C.GCPnts_AbscissaPoint.Length_s(flat, 0., 1.)) < 1e-9,
            C.GCPnts_AbscissaPoint.Length_s(flat, 0., 1.))

    # 1. one division, not a doubling loop up to the budget
    n = C._curve_count(flat, 0., 1., 35., 0., 35., 1000)
    S.eq("collapsed.curve_count", n, 1)

    # 2. parameters come back even though equal steps cannot be sampled
    params = C._parameters(flat, 3, 0., 1.)
    S.eq("collapsed.param_count", len(params), 4)
    S.check("collapsed.params_finite", bool(np.all(np.isfinite(params))),
            list(np.round(params, 6)))
    S.check("collapsed.params_monotone", bool(np.all(np.diff(params) >= 0)),
            list(np.round(params, 6)))

    # 3. a zero tangent is a stalled endpoint, not a reason to fail the part
    bent = C._turn([[0., 0., 0.], [1., 0., 0.], [2., 0., 0.]])
    S.eq("turn.zero_tangent_count", len(bent), 2)
    S.check("turn.zero_tangent_finite", bool(np.all(np.isfinite(bent))),
            list(np.round(bent, 6)))
    S.check("turn.zero_tangent_is_straight", float(np.max(bent)) == 0.0,
            list(np.round(bent, 6)))
    zero = C._turn([[0., 0., 0.], [0., 0., 0.]])
    S.eq("turn.all_zero_count", len(zero), 1)
    S.check("turn.all_zero_value", float(zero[0]) == 0.0, float(zero[0]))

    # a real circle is untouched: a 35 degree step needs more than one segment
    circle = GeomAdaptor_Curve(Geom_Circle(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 10.))
    S.check("circle.curve_count", C._curve_count(circle, 0., 2 * math.pi, 35., 0., 35., 1000) >= 2,
            C._curve_count(circle, 0., 2 * math.pi, 35., 0., 35., 1000))
    arc = C._parameters(circle, 8, 0., 2 * math.pi)
    S.eq("circle.param_count", len(arc), 9)
    S.check("circle.params_monotone", bool(np.all(np.diff(arc) > 0)),
            list(np.round(arc, 4)))
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.gp import gp_Circ
    edge = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 10.)).Edge()
    S.check("circle.edge_ok", not edge.IsNull())
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)

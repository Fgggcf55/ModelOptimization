"""Figure: the score is flat, so the cut is not a decision.

Two panels over the same face 288.

Left: which of the 24 identical-once-you-look openings the reference cuts.  The
twelve verticals are drawn; the pills they pass through are filled dark.  Twelve
pills are cut and twelve are not, and the twelve that are not are the same size,
the same shape and carry the same score.

Right: the same plate filled by score group.  Eight of the fourteen reference
lines sit at the minimum of their face and are tied with six to forty-five other
candidates, so the number cannot be what picks them.  What picks them is the
order the edges sit in the face's array -- data, not geometry.

    ./runtime/python.exe tests/_scratch/fig_ties.py
    powershell -NoProfile -ExecutionPolicy Bypass -File tests/_scratch/render_fig.ps1 `
        D:/moi_capture/_oracle/fig_ties.json `
        docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/ties-decide-not-score.png
"""

import json
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import replay as rp  # noqa: E402

FIG = "D:/moi_capture/_oracle/fig_ties.json"
OUT = "docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/ties-decide-not-score.png"
U0, U1, V0, V1 = 0.0, 425.0, 1.5, 75.0

# one colour per score group, darkest = cheapest
GROUP = ["#1E293B", "#3B82F6", "#0EA5E9", "#14B8A6", "#F59E0B", "#94A3B8"]


def ring_poly(pts, fill, stroke, width=1.0):
    return dict(pts=[[round(float(x), 3), round(float(y), 3)] for x, y in pts],
                fill=fill, stroke=stroke, width=width)


def line_of(row):
    e = row[4]
    d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
    if abs(d[0]) < 1e-6:
        return "V", float(e["mid"][0])
    if abs(d[1]) < 1e-6:
        return "H", float(e["mid"][1])
    return "?", 0.0


def pill_groups(region, rows):
    """Each opening's cheapest score, keyed by ring index."""
    best = {}
    for r in rows:
        best[r[1]] = min(best.get(r[1], 1e18), r[0])
    order = {}
    for cost in sorted({round(v, 2) for v in best.values()}):
        order[cost] = len(order)
    return best, order


def main():
    region = ar.load(288)
    rows = ar.candidates(region)
    best, order = pill_groups(region, rows)

    used_u = sorted(u for u, _, _ in cm.VERTICALS)
    used_v = sorted({v for v, _, _ in cm.HORIZONTALS})
    cut_rings = set()
    for k, ring in enumerate(region[1:], 1):
        p = ring["pts"]
        c = 0.5 * (float(p[:, 0].min()) + float(p[:, 0].max()))
        if any(abs(c - w) < 0.3 for w in used_u):
            cut_rings.add(k)

    panel = []
    for kind in ("cut", "score"):
        polys = [ring_poly(region[0]["pts"], "#FFFFFF", "#CBD5E1", 1.4)]
        for k, ring in enumerate(region[1:], 1):
            if kind == "cut":
                fill = "#1E293B" if k in cut_rings else "#E2E8F0"
                stroke = "#0F172A" if k in cut_rings else "#94A3B8"
            else:
                fill = GROUP[min(order[round(best[k], 2)], len(GROUP) - 1)]
                stroke = "#0F172A" if k in cut_rings else "#FFFFFF"
            polys.append(ring_poly(ring["pts"], fill, stroke, 1.6))
        panel.append(polys)

    steps = [
        ("A", "被切的 12 个口", "12 个口中心有竖切（深色），另外 12 个没有；24 个口里 12 个同一尺寸"),
        ("B", "按分数上色", "同色 = 同一分数。深色组（3543.28）里 7 个被切、5 个没被切，分数分不开它们"),
    ]
    panels = []
    for idx, (tag, title, note) in enumerate(steps):
        panels.append(dict(
            x=24 if idx == 0 else 716, y=92, w=660, h=212, plotw=612,
            title="%s  %s" % (tag, title), note=note,
            bbox=[U0, V0, U1, V1],
            polys=panel[idx], segs=[], marks=[], tags=[],
            foot=""))

    # segments are per-panel: rebuild them here so each panel keeps its own set
    for idx, p in enumerate(panels):
        segs = []
        for u, a, b in cm.VERTICALS:
            segs.append(dict(ax="v", at=u, **{"from": a, "to": b},
                             color="#B91C1C", width=1.8, dash=False))
        for v, a, b in cm.HORIZONTALS:
            segs.append(dict(ax="h", at=v, **{"from": a, "to": b},
                             color="#B45309", width=1.8, dash=True))
        if idx == 1:
            for v in (20.2, 37.5, 56.3):
                segs.append(dict(ax="h", at=v, **{"from": U0, "to": U1},
                                 color="#0EA5E9", width=1.4, dash=True))
        p["segs"] = segs
        p["foot"] = "竖切 %d 条，横切 %d 条；24 个口里 %d 个被竖切穿过" % (
            len(cm.VERTICALS), len({v for v, _, _ in cm.HORIZONTALS}), len(cut_rings))

    card = dict(x=24, y=324, w=1352, h=204,
                title="分数在这一层没有分辨力，选的是数组顺序",
                lines=[
                    dict(text="① tessellate2.c:1188 的分数 = 三条边平均长 × 30 / 公差 + 两个角罚分（90° 记 0，270° 记 10）", size=13.5, color="#0F172A"),
                    dict(text="② 面 288 的 157 个候选里，96 个来自那 12 个同尺寸的口，只占两个分数：48 个 3543.28、48 个 4862.02", size=13.5, color="#0F172A"),
                    dict(text="③ 参考顺序的 14 刀里，9 刀正好是该面最小值（与 2~45 个候选并列），另外 5 刀不是；全程共跨过 118 个更便宜的候选", size=13.5, color="#0F172A"),
                    dict(text="④ 所以「谁等」不是几何决定：并列时取面里边数组的第一个最小 —— 顺序来自数据结构，不来自形状", size=13.5, bold=True, color="#B91C1C"),
                    dict(text="下一步：读 MakeVertexSplitPolyEdge（tessellate2.c:4755）与切分例程，看切开后新面的环/边按什么次序进数组", size=13.5, bold=True, color="#B45309", gap=6),
                ])

    fig = dict(width=1400, height=548, bg="#FFFFFF",
               texts=[dict(text="面 288：12 个口被切，另外 12 个为什么没被切", x=24, y=26, size=25, bold=True, color="#0F172A"),
                      dict(text="红=竖切，橙虚线=横切，蓝虚线=没被采用的三个横切线位置；右图同色即同分",
                           x=24, y=64, size=14.5, color="#64748B")],
               panels=panels, card=card)
    with open(FIG, "w", encoding="utf-8") as fh:
        json.dump(fig, fh, ensure_ascii=False, indent=1)
    print("wrote %s" % FIG)
    print("render: powershell -NoProfile -ExecutionPolicy Bypass -File tests/_scratch/render_fig.ps1 %s %s"
          % (FIG, OUT))


if __name__ == "__main__":
    main()

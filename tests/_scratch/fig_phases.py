"""Figure: the four phases, drawn as the regions they leave behind.

Face 288 cut in the order section 52.3 forces, one phase per panel.  Each panel
draws the regions as they stand after that phase -- not the segments, the
regions -- because the point is that nobody chooses an extent: the shape of the
region is what bounds the line drawn in it.

    A   ten verticals, full height            11 regions
    B   the row at 55.8                       14
    C   the two verticals that waited         16
    D   the row at 15.7                       18   and 18/18 extents

    ./runtime/python.exe tests/_scratch/fig_phases.py
    powershell -NoProfile -ExecutionPolicy Bypass -File tests/_scratch/render_fig.ps1 `
        D:/moi_capture/_oracle/fig_phases.json `
        docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/four-phases.png
"""

import json
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import line_class as lc  # noqa: E402
import phase_order as po  # noqa: E402
import replay as rp  # noqa: E402
import row_walk as rw  # noqa: E402
import first_fit6 as ff6  # noqa: E402

FIG = "D:/moi_capture/_oracle/fig_phases.json"
OUT = "docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/four-phases.png"
U0, U1, V0, V1 = 0.0, 425.0, 1.5, 75.0


def ring_poly(pts, fill, stroke, width=1.0):
    return dict(pts=[[round(float(x), 3), round(float(y), 3)] for x, y in pts],
                fill=fill, stroke=stroke, width=width)


def region_polys(regions):
    """Every region as an outer ring plus its holes, drawn in that order."""
    out = []
    for r in regions:
        k = ff6.outer_index(r)
        out.append(ring_poly(r[k]["pts"], "#FFFFFF", "#E2E8F0"))
        for i, ring in enumerate(r):
            if i != k:
                out.append(ring_poly(ring["pts"], "#F1F5F9", "#94A3B8"))
    return out


def cut_segments(regions, pos, axis):
    """Apply one half-plane cut and report the pieces it leaves along the line.

    A piece's length is the region's own span, exactly what section 52.1 says the
    length is: the line is not given an end, the region it lands in supplies one.
    """
    out = []
    for k in range(len(regions) - 1, -1, -1):
        r = regions[k]
        if len(r) <= 1:
            continue
        m = np.array([pos, 0.0]) if axis == "V" else np.array([0.0, pos])
        d = np.array([0.0, 1.0]) if axis == "V" else np.array([1.0, 0.0])
        left, right = ar.split_region(r, m, d)
        if not left or not right:
            continue
        regions.pop(k)
        regions.extend([left, right])
        pts = [p for ring in r for p in ring["pts"]]
        if axis == "V":
            out.append((min(p[1] for p in pts), max(p[1] for p in pts)))
        else:
            out.append((min(p[0] for p in pts), max(p[0] for p in pts)))
    return sorted(out)


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    us = sorted(u for u, _, _ in cm.VERTICALS)
    rows = po.live_rows(boxes, [g["mid"] for g in rw.predict(region)["cuts"]], us)
    defer = {194.5, 304.5}
    want = rp.ref_boxes()

    steps = [("A", "十条竖切先落：11 块", "会等的两条还没出现，所以这十条一律从底画到顶"),
             ("B", "横切 55.8 落下：14 块", "半平面切过整块板，只切还有孔的区域；被切成两半的孔变成缺口"),
             ("C", "两条等着的竖切：16 块", "落在下半区，区域顶边就是刚落的横切 55.8；长度是区域的，不是选的"),
             ("D", "横切 15.7 落下：18 块", "格数与外接全对：18 / 18-18")]

    panels = []
    plan = po.plan(rows, us, defer)
    regions = [region]
    drawn = []
    for idx, ph in enumerate("ABCD"):
        for pos, axis, q in plan:
            if q != ph:
                continue
            for a, b in cut_segments(regions, pos, axis):
                drawn.append((pos, axis, ph, a, b))
        hit = len({rp.box(r) for r in regions} & want)
        segs = []
        for p, a, q, x0, x1 in drawn:
            color = "#B45309" if q == "C" else "#0F172A"
            if a == "V":
                segs.append(dict(ax="v", at=p, **{"from": x0, "to": x1},
                                 color=color, width=2.2, dash=False))
            else:
                segs.append(dict(ax="h", at=p, **{"from": x0, "to": x1},
                                 color="#475569", width=2.2, dash=True))
        title, note = steps[idx][1], steps[idx][2]
        panels.append(dict(
            x=24 if idx % 2 == 0 else 716, y=96 if idx < 2 else 424,
            w=660, h=300, plotw=612,
            title="%s  %s" % (ph, title), note=note,
            bbox=[U0, V0, U1, V1],
            polys=region_polys(regions),
            segs=segs, marks=[], tags=[],
            foot="此刻 %d 块，外接 %d/%d" % (len(regions), hit, len(want))))

    card = dict(x=24, y=744, w=1352, h=216,
                title="相位是稳的，等的名单还不稳",
                lines=[
                    dict(text="① 相位顺序没有位置：先画不等横切的竖切，再落横切，再画等横切的竖切，最后落剩下的横切", size=13.5, color="#0F172A"),
                    dict(text="② 相位 C 的长度不是选的：线落在下半区，区域顶边就是 55.8，所以它到 55.8 为止（§52.1）", size=13.5, color="#0F172A"),
                    dict(text="③ 4096 个「谁等」里只有 1 个给出 18 格 + 18/18：{194.5, 304.5} —— 名单唯一，是答案不是自由度", size=13.5, color="#0F172A"),
                    dict(text="④ 但名单推不出来：278 与 194.5 的孔局部同构（一条跨行孔 + 一条下方闭合孔），一个等一个不等", size=13.5, color="#B91C1C"),
                    dict(text="下一步：去 decomp/tessellate2.c 的分解状态机找「谁等」的来源；本图只证明相位对、名单唯一", size=13.5, bold=True, color="#B45309", gap=6),
                ])

    fig = dict(width=1400, height=984, bg="#FFFFFF",
               texts=[dict(text="面 288：四个相位，一条线一个后果", x=24, y=26, size=25, bold=True, color="#0F172A"),
                      dict(text="每格画的是相位结束时还站着的区域；黑=竖切，灰虚线=横切，琥珀=等横切的两条竖切",
                           x=24, y=64, size=14.5, color="#64748B")],
               panels=panels, card=card)
    with open(FIG, "w", encoding="utf-8") as fh:
        json.dump(fig, fh, ensure_ascii=False, indent=1)
    print("wrote %s" % FIG)
    print("render: powershell -NoProfile -ExecutionPolicy Bypass -File tests/_scratch/render_fig.ps1 %s %s"
          % (FIG, OUT))


if __name__ == "__main__":
    main()

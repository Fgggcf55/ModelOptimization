"""Figure: what the wiring looks like when the part is allowed n-gons.

Face 288 of the back panel is the case this whole exercise is about: one 425 x
73.5 mm plane with 24 openings.  Every cell comes back as a single closed loop
with the hole arcs stitched straight into it, so each cell is an n-gon of a few
dozen to a couple of hundred vertices -- never a quad.

Draws MoI's 18 cells, ours 15, and a zoom with the loop's vertices marked.

    python tests/_scratch/pic_wire.py     ->  D:/moi_capture/_oracle/pic_wire_fig.json
"""
import json
import sys

import numpy as np

SRC = "D:/moi_capture/_oracle/pic288.json"
FIG = "D:/moi_capture/_oracle/pic_wire_fig.json"

PALETTE = ["#DBEAFE", "#DCFCE7", "#FEF3C7", "#EDE9FE", "#FFE4E6", "#CFFAFE"]
MOI_INK, OUR_INK = "#1D4ED8", "#15803D"


def loops(d, key):
    return [p["pts"] if isinstance(p, dict) else p for p in d[key]]


def sides(polys):
    return [len(p) for p in polys]


def main():
    d = json.load(open(SRC, encoding="utf-8"))
    box = d["box"]
    moi, ours = loops(d, "ref"), loops(d, "model")

    ms, os_ = sides(moi), sides(ours)
    print("MoI %d cells, sides %d..%d, vertices %d" % (len(moi), min(ms), max(ms), sum(ms)))
    print("ours %d cells, sides %d..%d, vertices %d" % (len(ours), min(os_), max(os_), sum(os_)))

    def cells(polys, ink):
        out = []
        for i, p in enumerate(polys):
            fill = PALETTE[i % len(PALETTE)]
            out.append(dict(pts=[[round(float(x), 3), round(float(z), 3)] for x, z in p],
                            fill=fill, stroke=ink, width=1.1, fillex="alternate"))
        return out

    # pick a cell small enough to zoom into that still carries a big cut-out:
    # one column wide, more than half the plate tall, and the most vertices of
    # the cells that match (that is the one the big circle is stitched into).
    def ext(p):
        a = np.array(p, float)
        return a[:, 0].min(), a[:, 0].max(), a[:, 1].min(), a[:, 1].max()

    cand = []
    for i, p in enumerate(ours):
        x0, x1, z0, z1 = ext(p)
        if 40 < (x1 - x0) < 150 and (z1 - z0) > 30:
            cand.append((len(p), i))
    big = max(cand)[1]
    lo_x, hi_x, lo_z, hi_z = ext(ours[big])
    pad = 5
    lo_x, hi_x, lo_z, hi_z = lo_x - pad, hi_x + pad, lo_z - pad, hi_z + pad
    pts = np.array(ours[big], float)
    print("zoom cell %d: %d vertices, box x[%.1f,%.1f] z[%.1f,%.1f]"
          % (big, len(pts), lo_x, hi_x, lo_z, hi_z))

    neighbours = []
    for i, p in enumerate(ours):
        if i == big:
            continue
        x0, x1, z0, z1 = ext(p)
        if x1 < lo_x or x0 > hi_x or z1 < lo_z or z0 > hi_z:
            continue
        neighbours.append(dict(pts=[[round(float(x), 3), round(float(z), 3)] for x, z in p],
                               fill="#F8FAFC", stroke="#CBD5E1", width=1.0, fillex="alternate"))
    print("neighbours in the zoom: %d" % len(neighbours))

    fig = {
        "width": 1120, "height": 1010, "bg": "#FFFFFF",
        "texts": [
            {"text": "允许多边面时的布线", "x": 24, "y": 22, "size": 27, "bold": True, "color": "#0F172A"},
            {"text": "04 后面板 face 288 · 平面 425 × 73.5 mm · 24 个开口 · 每一格都是一条闭合环路，孔口直接串在环路里，所以格子的边数是几十到两百", "x": 25, "y": 62, "size": 13.5, "bold": False, "color": "#475569"},
        ],
        "panels": [
            {"x": 24, "y": 104, "w": 1072, "h": 290, "clip": True,
             "title": "MoI 5.0 的 18 格",
             "note": "边数 %d – %d，共 %d 个顶点；横切 4 条、竖切 12 条" % (min(ms), max(ms), sum(ms)),
             "bbox": [box[0], box[2], box[1], box[3]],
             "polys": cells(moi, MOI_INK), "marks": [],
             "foot": "每一格都是一条闭合环路，没有内部边——孔口被并进外环，格子自己就是 n 边形"},
            {"x": 24, "y": 404, "w": 1072, "h": 290, "clip": True,
             "title": "ForgeBridge 现在的 15 格",
             "note": "边数 %d – %d，共 %d 个顶点；首刀 V382 正确，第二刀走了 H55.8" % (min(os_), max(os_), sum(os_)),
             "bbox": [box[0], box[2], box[1], box[3]],
             "polys": cells(ours, OUR_INK), "marks": [],
             "foot": "同为 n 边形，但这版少 3 格：横切只落了 2 条，中段 4 个孔口各自成格、没有连成一条"},
            {"x": 24, "y": 704, "w": 560, "h": 286, "clip": True,
             "title": "放大：一格 = 一条环路",
             "note": "%d 个顶点 · 圆点是环路顶点 · 大圆孔的那段圆弧就串在这里" % len(pts),
             "bbox": [lo_x, lo_z, hi_x, hi_z],
             "polys": neighbours + [dict(pts=[[round(float(x), 3), round(float(z), 3)] for x, z in pts],
                                         fill=PALETTE[big % len(PALETTE)], stroke=OUR_INK, width=1.5,
                                         fillex="alternate")],
             "dots": [[round(float(x), 3), round(float(z), 3)] for x, z in pts],
             "dotsize": 1.7, "dotcolor": "#0F766E",
             "marks": [],
             "foot": "外框四条直边 + 孔口一段圆弧 + 两者之间的两条短边，合成一个 %d 边形" % len(pts)},
        ],
        "card": {
            "x": 600, "y": 704, "w": 496, "h": 286,
            "title": "两种口径的差别",
            "lines": [
                {"text": "格数", "size": 13.5, "bold": False, "color": "#64748B"},
                {"text": "MoI 18 格　我们 15 格（少 3 格）", "size": 13.5, "bold": True, "color": "#0F172A", "indent": 12},
                {"text": "每格边数", "size": 13.5, "bold": False, "color": "#64748B", "gap": 8},
                {"text": "MoI %d–%d　我们 %d–%d" % (min(ms), max(ms), min(os_), max(os_)), "size": 13.5, "bold": True, "color": "#0F172A", "indent": 12},
                {"text": "环路顶点合计", "size": 13.5, "bold": False, "color": "#64748B", "gap": 8},
                {"text": "MoI %d　我们 %d" % (sum(ms), sum(os_)), "size": 13.5, "bold": True, "color": "#0F172A", "indent": 12},
                {"text": "差在哪", "size": 13.5, "bold": False, "color": "#64748B", "gap": 8},
                {"text": "首刀都是 V382；第二刀 MoI 是 V344.5，我们走了 H55.8（孔的中横线），", "size": 12.5, "bold": False, "color": "#475569", "indent": 12},
                {"text": "横切因此只落 2 条，18 − 15 = 3 正好等于缺的 3 条横切。", "size": 12.5, "bold": False, "color": "#475569", "indent": 12},
                {"text": "要让格子像 MoI 一样少而长，得先修第二刀的选择（孔失效规则），", "size": 12.5, "bold": False, "color": "#B91C1C", "gap": 10, "indent": 12},
                {"text": "多边面本身没有问题——孔口串进环路这件事，两边是一致的。", "size": 12.5, "bold": False, "color": "#B91C1C", "indent": 12},
            ],
        },
    }
    json.dump(fig, open(FIG, "w", encoding="utf-8"), ensure_ascii=False)
    print("wrote", FIG)


if __name__ == "__main__":
    sys.exit(main())

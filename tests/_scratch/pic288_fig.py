"""Figure for face 288: MoI's 18 cells, our 15, and the two overlaid.

    python tests/_scratch/pic288_fig.py
"""
import json

SRC = "D:/moi_capture/_oracle/pic288.json"
FIG = "D:/moi_capture/_oracle/pic288_fig.json"

MOI_FILL, MOI_EDGE = "#E0EAFF", "#1D4ED8"
OUR_FILL, OUR_EDGE = "#DCFCE7", "#15803D"

PANEL_W = 1180
PANEL_H = 330
TOP = 108


def boxes(polys):
    out = []
    for p in polys:
        xs = [q[0] for q in p]
        zs = [q[1] for q in p]
        out.append((min(xs), max(xs), min(zs), max(zs)))
    return out


def breaks(bx, lo, hi, tol=0.05):
    """Internal boundaries of a set of boxes along one axis."""
    vals = set()
    for b in bx:
        vals.add(round(b[0], 2))
        vals.add(round(b[1], 2))
    return sorted(v for v in vals if lo + tol < v < hi - tol)


def main():
    d = json.load(open(SRC, encoding="utf-8"))
    box = d["box"]
    mo = [p for p in d["ref"]]
    us = [c["pts"] for c in d["model"]]

    mb, ub = boxes(mo), boxes(us)
    mv = breaks([(b[0], b[1], b[2], b[3]) for b in mb], box[0], box[1])
    uv = breaks([(b[0], b[1], b[2], b[3]) for b in ub], box[0], box[1])
    mh = sorted({round(b[2], 2) for b in mb} | {round(b[3], 2) for b in mb})
    uh = sorted({round(b[2], 2) for b in ub} | {round(b[3], 2) for b in ub})
    mh = [v for v in mh if box[2] + 0.05 < v < box[3] - 0.05]
    uh = [v for v in uh if box[2] + 0.05 < v < box[3] - 0.05]

    print("MoI  %d cells, vertical breaks %s" % (len(mo), mv))
    print("     horizontal breaks %s" % mh)
    print("ours %d cells, vertical breaks %s" % (len(us), uv))
    print("     horizontal breaks %s" % uh)
    same_v = sorted(set(mv) & set(uv))
    only_m = sorted(set(mv) - set(uv))
    only_u = sorted(set(uv) - set(mv))
    print("shared vertical: %s" % same_v)
    print("only MoI: %s   only ours: %s" % (only_m, only_u))

    panels = [
        {"x": 40, "y": TOP, "w": PANEL_W, "h": PANEL_H,
         "title": "MoI 5.0（参考）",
         "note": "%d 格 · 竖切 %d 条 · 横切 %d 条" % (len(mo), len(mv), len(mh)),
         "bbox": [box[0], box[2], box[1], box[3]],
         "polys": [{"pts": p, "fill": MOI_FILL, "stroke": MOI_EDGE, "width": 1.6} for p in mo],
         "marks": [],
         "foot": "主平面 425 × 73.5，24 个开口；每格是一个 ngon，孔口直接串在环里"},
        {"x": 40, "y": TOP + PANEL_H + 14, "w": PANEL_W, "h": PANEL_H,
         "title": "ForgeBridge（当前口径）",
         "note": "%d 格 · 竖切 %d 条 · 横切 %d 条 · 首刀 V382 正确" % (len(us), len(uv), len(uh)),
         "bbox": [box[0], box[2], box[1], box[3]],
         "polys": [{"pts": p, "fill": OUR_FILL, "stroke": OUR_EDGE, "width": 1.6} for p in us],
         "marks": [],
         "foot": "第二刀切在 H55.8（孔的中横线），参考切在 V344.5；横切线因此几乎全缺"},
        {"x": 40, "y": TOP + 2 * (PANEL_H + 14), "w": PANEL_W, "h": PANEL_H,
         "title": "叠在一起看",
         "note": "灰虚线 = MoI 的边　蓝实线 = 我们的边　只有虚线没有实线的地方 = 我们少切的那一刀",
         "bbox": [box[0], box[2], box[1], box[3]],
         "polys": ([{"pts": p, "fill": "", "stroke": "#8794A8", "width": 2.0, "dash": True} for p in mo]
                   + [{"pts": p, "fill": "", "stroke": "#1D4ED8", "width": 1.2} for p in us]),
         "marks": [],
         "foot": "右侧 344.5 / 382 一带基本重合；左半段和中间几个孔口的切法完全不同"},
    ]

    card = {
        "x": 40, "y": TOP + 3 * (PANEL_H + 14) - 6, "w": PANEL_W, "h": 150,
        "title": "同一块板，两边的差别",
        "lines": [
            {"text": "格数　　MoI 18 格　　我们 15 格（少 3 格）", "size": 14, "color": "#0F172A"},
            {"text": "竖切线　MoI %d 条，我们 %d 条，其中 %d 条完全重合"
                     % (len(mv), len(uv), len(same_v)), "size": 14, "color": "#334155", "gap": 4},
            {"text": "横切线　MoI %d 条（%s）　我们 %d 条（%s）"
                     % (len(mh), " / ".join("%.1f" % v for v in mh),
                        len(uh), " / ".join("%.1f" % v for v in uh)),
             "size": 14, "color": "#334155", "gap": 4},
        ],
    }

    fig = {
        "width": 1260,
        "height": card["y"] + card["h"] + 24,
        "bg": "#FFFFFF",
        "texts": [
            {"x": 40, "y": 26, "size": 25, "bold": True, "color": "#0F172A",
             "text": "04 后面板 face 288：我们的模型 vs MoI 5.0"},
            {"x": 40, "y": 64, "size": 13.5, "color": "#475569",
             "text": "模型用与板 G 完全相同的一套规则跑同一块板；格数、竖切、横切三项都还对不上"},
        ],
        "panels": panels,
        "card": card,
    }
    with open(FIG, "w", encoding="utf-8") as fh:
        json.dump(fig, fh, ensure_ascii=False)
    print("wrote %s  %dx%d" % (FIG, fig["width"], fig["height"]))


if __name__ == "__main__":
    main()

"""Turn pic_g.json into a figure description, and draw it with System.Drawing.

The machine has no matplotlib and no PIL, but PowerShell has System.Drawing, so
this writes a small description file (colours, labels, Chinese copy) and a plain
ASCII renderer script reads it.  Chinese lives in the JSON, never in the .ps1.

    python tests/_scratch/pic_g_fig.py
"""
import json

SRC = "D:/moi_capture/_oracle/pic_g.json"
FIG = "D:/moi_capture/_oracle/pic_g_fig.json"

BLUE = ("#DBEAFE", "#1D4ED8")
GREEN = ("#DCFCE7", "#15803D")
VIOLET = ("#EDE9FE", "#6D28D9")
AMBER = ("#FEF3C7", "#B45309")
CUT = "#DC2626"
FAKE = "#DB2777"

PANEL_H = 330
ROW1 = 116
ROW2 = ROW1 + PANEL_H + 16


def centroid(cell):
    xs = [p[0] for p in cell["pts"]]
    return sum(xs) / len(xs)


def tone(cell):
    c = centroid(cell)
    if c < 30:
        return BLUE
    if c < 100:
        return GREEN
    return VIOLET


def polys(cells):
    out = []
    for cell in cells:
        fill, stroke = tone(cell)
        out.append({"pts": cell["pts"], "fill": fill, "stroke": stroke, "width": 2})
    return out


def main():
    d = json.load(open(SRC, encoding="utf-8"))
    after = d["after"]["cells"]
    before = d["before"]["cells"]
    moi = [dict(c) for c in d["moi"]]

    panels = [
        {
            "x": 40, "y": ROW1, "w": 700, "h": PANEL_H,
            "title": "MoI 5.0（参考）",
            "note": "切序 x=30 → x=100　　3 格",
            "bbox": [0, 0, 140, 60],
            "polys": polys(moi),
            "marks": [{"at": 30, "label": "x=30", "color": CUT},
                      {"at": 100, "label": "x=100", "color": CUT}],
            "foot": "板 140 × 60 mm，大孔 40×40 在 x=30，小孔 16×16 在 x=100",
        },
        {
            "x": 760, "y": ROW1, "w": 700, "h": PANEL_H,
            "title": "ForgeBridge（修复后）",
            "note": "切序 x=30 → x=100　　3 格",
            "bbox": [0, 0, 140, 60],
            "polys": polys(after),
            "marks": [{"at": 30, "label": "x=30", "color": CUT},
                      {"at": 100, "label": "x=100", "color": CUT}],
            "foot": "与参考件偏差 0.000 mm，三格顶点数 8 / 12 / 8 全部相同",
        },
        {
            "x": 40, "y": ROW2, "w": 700, "h": PANEL_H,
            "title": "ForgeBridge（修复前）",
            "note": "切序 x=30 → x=70 → z=30　　4 格",
            "bbox": [0, 0, 140, 60],
            "polys": polys(before),
            "marks": [{"at": 30, "label": "x=30", "color": CUT},
                      {"at": 70, "label": "x=70 伪边", "color": FAKE},
                      {"at": 100, "label": "x=100 没切到", "color": "#94A3B8"}],
            "foot": "多切了一条零件上并不存在的边，右边被劈成上下两半",
        },
    ]

    card = {
        "x": 760, "y": ROW2, "w": 700, "h": PANEL_H,
        "title": "这块板上发生了什么",
        "lines": [
            {"text": "MoI 5.0　　　x=30 → x=100　　　3 格", "size": 14.5, "color": "#334155"},
            {"text": "修复后　　　　x=30 → x=100　　　3 格　✓ 完全一致",
             "size": 14.5, "color": "#15803D", "gap": 6},
            {"text": "修复前　　　　x=30 → x=70 → z=30　　4 格",
             "size": 14.5, "color": "#B45309", "gap": 6},
            {"text": "", "size": 6, "gap": 14},
            {"text": "两处修复缺一不可", "size": 14, "bold": True, "color": "#0F172A"},
            {"text": "① 切线必须还站在原边的两个端点上", "size": 13.5, "color": "#334155", "gap": 4},
            {"text": "挡掉 stitch 拼环造出的伪边 x=70", "size": 12.5, "color": "#64748B", "indent": 24},
            {"text": "② 跳过外环按面积找最大环，不能固定跳 ring 0", "size": 13.5,
             "color": "#334155", "gap": 4},
            {"text": "否则会去切板的中线 z=30，多出一格", "size": 12.5, "color": "#64748B", "indent": 24},
        ],
    }

    fig = {
        "width": 1500, "height": ROW2 + PANEL_H + 30, "bg": "#FFFFFF",
        "texts": [
            {"x": 40, "y": 30, "size": 26, "bold": True, "color": "#0F172A",
             "text": "板 G：第一块与 MoI 完全对上的零件"},
            {"x": 40, "y": 70, "size": 14.5, "color": "#475569",
             "text": "140 × 60 的板，一个大孔一个小孔；格数、切序、每格顶点全部一致，"
                     "修复前后只差两处判断"},
        ],
        "panels": panels,
        "card": card,
    }
    with open(FIG, "w", encoding="utf-8") as fh:
        json.dump(fig, fh, ensure_ascii=False, indent=1)
    print("wrote %s  %dx%d  (%d panels)" % (FIG, fig["width"], fig["height"], len(panels)))


if __name__ == "__main__":
    main()

"""Figure: the horizontal cuts are row middles, not chosen lines.

Two views of face 288: the middles the row walk produces (blue / amber, plus the
one wall in grey), and the four horizontal cuts MoI actually makes in red.  The
two 15.7 and 55.8 lines are the same line in both.

    python tests/_scratch/pic_rows.py
    powershell -NoProfile -ExecutionPolicy Bypass -File tests/_scratch/render_fig.ps1 `
        D:/moi_capture/_oracle/pic_rows_fig.json `
        docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/row-walk.png
"""
import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar
import first_fit6 as ff6
import row_walk as rw

FIG = "D:/moi_capture/_oracle/pic_rows_fig.json"
BLUE, AMBER, GREY, RED = "#1D4ED8", "#B45309", "#94A3B8", "#B91C1C"


def main():
    region = ar.load(288)
    p = rw.predict(region)
    u0, u1, v0, v1 = p["frame"]

    frame = dict(pts=[[u0, v0], [u1, v0], [u1, v1], [u0, v1]],
                 fill="#F1F5F9", stroke="#CBD5E1", width=1.4)
    holes = []
    for o in p["opens"]:
        pts = region[o["ring"]]["pts"]
        holes.append(dict(pts=[[round(float(x), 3), round(float(y), 3)] for x, y in pts],
                          fill="#FFFFFF", stroke="#94A3B8", width=1.0))
    print("frame u %.1f..%.1f v %.1f..%.1f, %d holes" % (u0, u1, v0, v1, len(holes)))

    rows = dict(x=24, y=104, w=1072, h=286, plotw=760,
                title="行：横切是孔带的中线",
                note="沿外环走一圈，问“这条带上还有没有孔”；孔带比一行还薄，行就把它整个吃进去，收在正中间",
                bbox=[u0, v0, u1, v1], polys=[frame] + holes,
                marks=[
                    dict(at=15.7, dir="y", color=BLUE, dy=-15,
                         label="15.7 = H15.7（下排槽中线）"),
                    dict(at=20.2, dir="y", color=AMBER, dy=17,
                         label="20.2 = ring 12 的中线"),
                    dict(at=37.5, dir="y", color=GREY,
                         label="37.5 = ring 9：墙，不切"),
                    dict(at=55.8, dir="y", color=BLUE,
                         label="55.8 = H55.8（上排方孔中线）"),
                ],
                foot="槽 15.4 厚、方孔 16.4 厚，板高 73.5：上下都铺不出一整行，所以一行穿过它们中间")

    moi = dict(x=24, y=404, w=1072, h=286, plotw=760,
               title="MoI 的 4 条横切",
               note="同一块面，参考件实际落的横切；15.7 与 55.8 就是上面那两条行中线",
               bbox=[u0, v0, u1, v1], polys=[frame] + holes,
               marks=[
                   dict(at=15.7, dir="y", color=RED, dy=-15, label="15.7 = H15.7"),
                   dict(at=20.7, dir="y", color=RED, dy=17, label="20.7 ≈ ring 12 的中线"),
                   dict(at=41.6, dir="y", color=RED, label="41.6 = ring 10/11 的下沿 40.7"),
                   dict(at=55.8, dir="y", color=RED, label="55.8 = H55.8"),
               ],
               foot="4 条里 3 条落在行中点上（±1 mm），第 4 条落在大孔的边上")

    fig = {
        "width": 1120, "height": 950, "bg": "#FFFFFF",
        "texts": [
            {"text": "横切不是选出来的，是行收出来的", "x": 24, "y": 22, "size": 27,
             "bold": True, "color": "#0F172A"},
            {"text": "04 后面板 face 288 · 平面 425 × 73.5 mm · 24 个开口 · "
                     "行中点由 tests/_scratch/row_walk.py 给出，参考横切来自 MoI 5.0 的 18 格",
             "x": 25, "y": 62, "size": 13.5, "bold": False, "color": "#475569"},
        ],
        "panels": [rows, moi],
        "card": {
            "x": 24, "y": 714, "w": 1072, "h": 208,
            "title": "对账：排中心线两条全中，另两条各有出处",
            "lines": [
                {"text": "参考的 4 条横切  15.7 / 20.7 / 41.6 / 55.8", "size": 13.5,
                 "bold": False, "color": "#64748B"},
                {"text": "15.7 与 55.8 是上下两排孔各自的中线，两排都是“比一行薄”的孔带 → 3/4 落在行中点上",
                 "size": 13.5, "bold": True, "color": "#0F172A", "indent": 12},
                {"text": "41.6 对不上任何行中点，它是 ring 10/11 的下沿 40.7（差 0.9）—— 墙的边，不是行的中线",
                 "size": 13.5, "bold": False, "color": "#475569", "indent": 12, "gap": 6},
                {"text": "k 阶梯（MoI 自己的 24 步，共 35 条横切）：31 条是行中点，4 条是墙的沿",
                 "size": 13.5, "bold": False, "color": "#0F172A", "gap": 10},
                {"text": "55.8 在 k=5 第一次出现，15.7 在 k=15 —— 单孔、前 4 个孔都没有横切，正是“多孔共存才收行”",
                 "size": 13.5, "bold": False, "color": "#0F172A", "indent": 12, "gap": 4},
                {"text": "§42.4 的疑问同时解开：H15.7 从第 0 步起就并列最小却从未被选中——它根本不参与“选线”",
                 "size": 12.5, "bold": False, "color": "#B91C1C", "indent": 12, "gap": 10},
            ],
        },
    }
    json.dump(fig, open(FIG, "w", encoding="utf-8"), ensure_ascii=False)
    print("wrote", FIG)


if __name__ == "__main__":
    sys.exit(main())

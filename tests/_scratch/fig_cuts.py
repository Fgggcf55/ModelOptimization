"""Figure: the two cells that two short verticals buy.

Face 288 in two panels.  Top: MoI's own cut set drawn as the pieces it really is
-- ten verticals to the top, two that stop at 55.8, and four row segments, one of
which is not even continuous.  Bottom: the same plate cut with every vertical run
to the top, which is what you get from the geometry alone, and what the two
verticals actually buy.

The point of the picture is that the difference is small and local: the bottom
panel is missing exactly two cells, and both sit where a vertical was allowed to
stop.  Everything else is identical, which is why a dozen predicates nearly
worked.

    ./runtime/python.exe tests/_scratch/fig_cuts.py
    powershell -NoProfile -ExecutionPolicy Bypass -File tests/_scratch/render_fig.ps1 `
        D:/moi_capture/_oracle/fig_cuts.json `
        docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/full-height-vs-reference.png
"""

import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import extents as ex  # noqa: E402
import line_class as lc  # noqa: E402
import replay as rp  # noqa: E402

FIG = "D:/moi_capture/_oracle/fig_cuts.json"
OUT = ("docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/"
       "full-height-vs-reference.png")
FLOOR, TOP, STOP = 1.5, 75.0, 55.8
ROWS = (15.7, 55.8)


def cell_polys(faces, fill, stroke):
    out = []
    for q in faces:
        p = q[:, :2] if q.shape[1] > 2 else q
        out.append(dict(pts=[[round(float(x), 3), round(float(y), 3)] for x, y in p],
                        fill=fill, stroke=stroke, width=1.0))
    return out


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    us = [u for u, _, _ in cm.VERTICALS]
    want = rp.ref_boxes()
    u0, u1, v0, v1 = 0.0, 425.0, 1.5, 75.0

    frame = dict(pts=[[u0, v0], [u1, v0], [u1, v1], [u0, v1]],
                 fill="#FFFFFF", stroke="#CBD5E1", width=1.2)
    holes = []
    for o in boxes:
        pts = region[o["ring"]]["pts"]
        holes.append(dict(pts=[[round(float(x), 3), round(float(y), 3)] for x, y in pts],
                          fill="#F1F5F9", stroke="#94A3B8", width=1.0))

    ref_short = {round(u, 1) for u, a, b in cm.VERTICALS if b < TOP - 1e-6}
    ref_v = [(u, a, b) for u, a, b in cm.VERTICALS]
    ref_h = [(v, a, b) for v, a, b in cm.HORIZONTALS]

    ref_faces = ex.build_all(ref_v, ref_h)
    ref_boxes = {ex.box(q) for q in ref_faces}

    tops = dict.fromkeys(us, TOP)
    full_h = ex.spans(boxes, us, tops, ROWS)
    full_v = [(u, FLOOR, tops[u]) for u in us]
    full_faces = ex.build_all(full_v, full_h)
    full_boxes = {ex.box(q) for q in full_faces}

    missing = sorted(ref_boxes - full_boxes)
    extra = sorted(full_boxes - ref_boxes)
    print("reference %d cells, full-height %d cells, missing %d, extra %d"
          % (len(ref_faces), len(full_faces), len(missing), len(extra)))
    for m in missing:
        print("  missing u %6.1f..%6.1f  v %5.1f..%5.1f" % m)
    for m in extra:
        print("  extra   u %6.1f..%6.1f  v %5.1f..%5.1f" % m)

    RED, BLUE, AMBER = "#B91C1C", "#1D4ED8", "#B45309"

    # top panel: the reference, drawn as pieces
    a_segs = []
    for u, va, vb in ref_v:
        short = u in ref_short
        a_segs.append(dict(ax="v", at=u, **{"from": va, "to": vb},
                           color=AMBER if short else RED, width=2.2 if short else 1.8))
    for v, ha, hb in ref_h:
        a_segs.append(dict(ax="h", at=v, **{"from": ha, "to": hb}, color=RED, width=1.8))

    a_tags = []

    b_segs = []
    for u, va, vb in full_v:
        b_segs.append(dict(ax="v", at=u, **{"from": va, "to": vb}, color=BLUE, width=1.8))
    for v, ha, hb in full_h:
        b_segs.append(dict(ax="h", at=v, **{"from": ha, "to": hb}, color=BLUE, width=1.8))

    # where the two panels differ: the cells the reference has that a
    # full-height cut cannot produce, framed on the bottom panel
    b_extra = []
    for mu0, mu1, mv0, mv1 in missing:
        b_extra.append(dict(pts=[[mu0, mv0], [mu1, mv0], [mu1, mv1], [mu0, mv1]],
                            fill="#FEF2F2", stroke="#B91C1C", width=1.4))
    b_marks = []
    b_tags = []

    pan_a = dict(x=24, y=96, w=1352, h=316, plotw=1284,
                 title="MoI 参考：12 竖切 + 4 段横切 = 18 格（外接 18/18）",
                 note="画成线段本身：深红 10 条到顶，琥珀 2 条停在 55.8；横切在 222..234.5 断开，因为那里 v=55.8 无孔",
                 bbox=[u0, v0, u1, v1], polys=[frame] + cell_polys(ref_faces, "#FFFFFF", "#E2E8F0") + holes,
                 segs=a_segs, tags=a_tags, marks=[],
                 foot="口径：cut_model.build 建图 + extents.build_all 计数；两条短竖切是参考解里唯一不可由几何推出的输入")

    pan_b = dict(x=24, y=440, w=1352, h=316, plotw=1284,
                 title="全高竖切 + 精确横切 = 16 格（外接 12/18）",
                 note="几何能推出来的全部：竖切全到顶，横切按 row_spans。红框是参考有、这里没有的格子（6 个，合成 4 个整高格）",
                 bbox=[u0, v0, u1, v1],
                 polys=[frame] + cell_polys(full_faces, "#FFFFFF", "#E2E8F0") + b_extra + holes,
                 segs=b_segs, tags=b_tags, marks=b_marks,
                 foot="缺 %d 格、多 %d 格；缺的都在 194.5 与 304.5 停下后 55.8 贯通的位置" % (len(missing), len(extra)))

    card = dict(x=24, y=784, w=1352, h=180,
                title="这两格为什么买不到：三条判据都在 278 与 304.5 之间失效",
                lines=[
                    dict(text="① 成本：只让 278 停（1086.3）比参考（1094.6）便宜 8.3，却只有 16 格；成本解释不了 18 格", size=13.5, color="#0F172A"),
                    dict(text="② 最小总长：全短（5410.1）也只有 16 格；矩形率两边都是 0%，格子因孔缺口全部非矩形", size=13.5, color="#0F172A"),
                    dict(text="③ 静态谓词：278 与 304.5 对横切逐项对称，一个整高一个停 → 停不停是顺序结果，不是几何判据", size=13.5, color="#0F172A"),
                    dict(text="结论：给定停法 → 18 格 / 18-18 已闭合；缺的只是「谁停」，而它必须由线的先后决定", size=13.5, bold=True, color="#B91C1C", gap=6),
                ])

    fig = {
        "width": 1400, "height": 980, "bg": "#FFFFFF",
        "texts": [
            dict(text="面 288：两条短竖切买来的那两格", x=24, y=26, size=25, bold=True, color="#0F172A"),
            dict(text="同一块板，同一批孔：上面是 MoI 的切集，下面是几何能推出来的切集。差 2 格，差在两条线上", x=24, y=64, size=14.5, color="#64748B"),
        ],
        "panels": [pan_a, pan_b],
        "card": card,
    }
    with open(FIG, "w", encoding="utf-8") as fh:
        json.dump(fig, fh, ensure_ascii=False, indent=1)
    print("wrote %s" % FIG)
    print("render: powershell -NoProfile -ExecutionPolicy Bypass -File tests/_scratch/render_fig.ps1 %s %s" % (FIG, OUT))


if __name__ == "__main__":
    main()

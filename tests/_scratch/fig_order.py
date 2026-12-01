"""Figure: the same fourteen positions, three orders, three drawings.

Last round's numbers said four different judgements of the final shape all fail.
This is the picture of why: the shape is not chosen, it is what falls out of the
order.  A cut here is a half-plane clipped to the region it lands in, so its length
is wherever that region's boundary happens to be when the cut is made.  Draw a
vertical before the row and it has to run floor to ceiling; draw it after and it
stops at the notch the row opened.

  A  ten verticals, then 55.8, then the two that stop, then 15.7    18 cells, 18/18
  B  the two short ones pulled before 55.8                           17 cells, 13/18
  C  55.8 first, everything after                                    16 cells,  7/18

Same twelve verticals, same two rows, in all three panels.  Red frames on B and C
mark cells the reference has and they do not.

    ./runtime/python.exe tests/_scratch/fig_order.py
    powershell -NoProfile -ExecutionPolicy Bypass -File tests/_scratch/render_fig.ps1 `
        D:/moi_capture/_oracle/fig_order.json `
        docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/order-decides-extent.png
"""

import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import line_class as lc  # noqa: E402
import replay as rp  # noqa: E402

FIG = "D:/moi_capture/_oracle/fig_order.json"
TEN = [56.0, 110.0, 124.5, 144.5, 164.5, 222.0, 234.5, 278.0, 344.5, 382.0]

ORDERS = [
    ("A   十条整高竖切 → 55.8 → 两条短线 → 15.7",
     [(u, "V") for u in TEN] + [(55.8, "H"), (194.5, "V"), (304.5, "V"), (15.7, "H")],
     "MoI 参考：横切先只在三条带子里落，两条短线因此只画到 55.8 下面"),
    ("B   把两条短线提到 55.8 之前",
     [(u, "V") for u in TEN] + [(194.5, "V"), (304.5, "V"), (55.8, "H"), (15.7, "H")],
     "同一批位置，只换了先后：它们穿过还没被横切打开的孔，只能画到顶"),
    ("C   55.8 先落，其余都在后面",
     [(55.8, "H")] + [(u, "V") for u in TEN] + [(194.5, "V"), (304.5, "V"), (15.7, "H")],
     "横切先落，整块板先被劈成上下两层，之后每条竖切都要在两层里各画一次"),
]


def bbox(region):
    us = [r["pts"][:, 0] for r in region]
    vs = [r["pts"][:, 1] for r in region]
    return (min(float(p.min()) for p in us), max(float(p.max()) for p in us),
            min(float(p.min()) for p in vs), max(float(p.max()) for p in vs))


def poly(pts, fill, stroke, width=1.0):
    return dict(pts=[[round(float(x), 3), round(float(y), 3)] for x, y in pts],
                fill=fill, stroke=stroke, width=width)


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    want = rp.ref_boxes()
    u0, u1, v0, v1 = 0.0, 425.0, 1.5, 75.0

    holes = [poly(region[o["ring"]]["pts"], "#CBD5E1", "#64748B", 0.9) for o in boxes]

    panels = []
    got_by = []
    for i, (title, order, note) in enumerate(ORDERS):
        regions = [region]
        for pos, axis in order:
            rp.apply_line(regions, pos, axis)
        got = {rp.box(r) for r in regions}
        got_by.append(got)
        hit = len(got & want)

        cells = []
        for k, r in enumerate(sorted(regions, key=lambda q: (bbox(q)[2], bbox(q)[0]))):
            shade = "#FFFFFF" if k % 2 else "#EFF6FF"
            cells.append(poly(r[0]["pts"], shade, "#3B82F6", 1.1))

        missing = []
        if i == 1:
            for mu0, mu1, mv0, mv1 in sorted(want - got):
                missing.append(poly([[mu0, mv0], [mu1, mv0], [mu1, mv1], [mu0, mv1]],
                                    "#FEE2E2", "#B91C1C", 1.7))

        panels.append(dict(
            x=12, y=88 + i * 312, w=986, h=300,
            title=title,
            note="%s   ·   %d 格，外接 %d/18" % (note, len(regions), hit),
            bbox=[u0, v0, u1, v1], plotw=918,
            polys=cells + holes + missing, marks=[]))
    _ = got_by

    base = 88 + 3 * 312
    foot = [
        ("线段长度不是事先定的", 19, True, "#0F172A"),
        ("切的是半平面，长度由切那一刻的区域边界给。A 里 194.5 只到 55.8，是因为 55.8 先把它上方的区域切了出去，",
         13.5, False, "#334155"),
        ("而那块区域没有孔、不再切；B / C 里没有这条边界，它只能画到顶。红底格子 = 参考有、这一格没有的。",
         13.5, False, "#334155"),
    ]
    texts = [dict(text="同一个切集，三种顺序：18 / 17 / 16 格", x=12, y=26, size=22,
                  bold=True, color="#0F172A"),
             dict(text="face 288 · 12 条竖切 + 2 条横切 · 位置完全相同，只有先后不同",
                  x=12, y=60, size=13.5, bold=False, color="#475569")]
    y = base + 6
    for t, size, bold, color in foot:
        texts.append(dict(text=t, x=12, y=y, size=size, bold=bold, color=color))
        y += 30 if size > 15 else 24

    d = dict(width=1010, height=y + 14, bg="#FFFFFF", texts=texts, panels=panels)
    json.dump(d, open(FIG, "w"), ensure_ascii=False, indent=1)
    for name, g in zip("ABC", got_by):
        print("  %s: %d cells, extents %d/18, extra %d"
              % (name, len(g), len(g & want), len(g - want)))
    print("  wrote %s" % FIG)


if __name__ == "__main__":
    main()

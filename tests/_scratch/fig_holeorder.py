"""The hole order is the key: same face, same holes, three orders.

order_wires.py asked MoI the same question three times -- all 24 holes present,
only their order in the file changed -- and the verticals moved.  File order
reproduces the reference exactly (12/12), reverse order moves one line
(194.5 -> 194.0), u-sorted moves eight.

    ./runtime/python.exe tests/_scratch/fig_holeorder.py
    powershell -File tests/_scratch/render_fig.ps1 -Json D:/moi_capture/_oracle/fig_holeorder.json -Out D:/moi_capture/_oracle/fig_holeorder.png
"""

import json

SRC = "D:/moi_capture/_oracle/order_wires.json"
OUT = "D:/moi_capture/_oracle/fig_holeorder.json"

REF = [56.0, 110.0, 124.5, 144.5, 164.5, 194.5, 222.0, 234.5, 278.0, 304.5,
       344.5, 382.0]
ROWS = [("w_base", "文件序（24 孔原样）", 3.30),
        ("w_rev", "把 24 个孔倒序写", 2.30),
        ("w_usort", "把 24 个孔按 u 升序重写", 1.30)]
BLUE, RED, GREY = "#1D4ED8", "#B91C1C", "#94A3B8"


def main():
    data = json.load(open(SRC, encoding="utf-8"))
    segs, tags = [], []

    segs.append(dict(ax="h", at=4.30, frm=40, to=440, color=GREY, width=1.0))
    for u in REF:
        segs.append(dict(ax="v", at=u, frm=4.05, to=4.55, color="#0F766E", width=2.4))
    tags.append(dict(at=[44, 4.62], text="MoI 参考：12 条竖切（18 格）", color="#0F766E"))

    moved_total = 0
    for key, label, y in ROWS:
        got = data.get(key)
        if not got:
            continue
        us = [u for u in got["u"] if 1.0 < u < 424.0]
        segs.append(dict(ax="h", at=y, frm=40, to=440, color=GREY, width=1.0))
        miss = []
        for u in us:
            on = any(abs(u - r) <= 0.35 for r in REF)
            if not on:
                miss.append(u)
            segs.append(dict(ax="v", at=u, frm=y - 0.26, to=y + 0.26,
                             color=BLUE if on else RED, width=2.0))
        moved_total += len(miss)
        note = "%d/%d 条与参考重合" % (len(us) - len(miss), len(us))
        if miss:
            note += "；偏离 " + "、".join("%.1f" % u for u in miss)
        tags.append(dict(at=[44, y + 0.34],
                         text="%s  ——  %s  ——  %d 格" % (label, note, got["cells"]),
                         color="#334155"))

    panel = dict(
        x=24, y=92, w=1352, h=430, plotw=1296,
        title="同一个面、同样 24 个孔，只改孔在文件里的顺序：格数都是 18，竖切位置跟着动",
        note="绿 = MoI 参考的 12 条竖切；蓝 = 该实验与参考重合；红 = 偏出参考",
        bbox=[40, 0.8, 440, 5.15],
        polys=[], segs=segs, marks=[],
        tags=tags,
        foot="格数不随顺序变，位置随顺序变——所以“谁等”是顺序的函数，不是几何的函数。",
    )

    fig = dict(width=1400, height=560, bg="#FFFFFF",
               title="孔序就是那把钥匙：格数三次都是 18，竖切三次不一样",
               sub="order_wires.py  ·  MoI 5.0 实测，每一条都是一次真实 tessellation",
               panels=[panel])
    json.dump(fig, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("wrote %s  (moved lines total: %d)" % (OUT, moved_total))


if __name__ == "__main__":
    main()

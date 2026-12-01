"""Where 360 policies land on the ladder, and where the phase engine is.

A scatter of two numbers (cells, boxes) was unreadable -- nearly every policy
gives the same pair -- so the picture is a histogram of the one number that has
range: how many of the 24 rungs a policy gets right.

    ./runtime/python.exe tests/_scratch/fig_policy.py
"""

import collections
import json

SRC = "D:/moi_capture/_oracle/policy_bands.json"
OUT = "D:/moi_capture/_oracle/fig_policy.json"
ENGINE = 18          # phase_order --ladder
MOI = 24


def bar(x0, x1, h, fill, stroke="#FFFFFF"):
    return dict(pts=[[x0, 0.0], [x1, 0.0], [x1, h], [x0, h]],
                fill=fill, stroke=stroke, width=1.0)


def main():
    data = json.load(open(SRC, encoding="utf-8"))
    counts = collections.Counter(int(e["rungs"]) for e in data)
    top = max(counts.values())
    print("policies %d  rungs %s" % (len(data), dict(sorted(counts.items()))))

    # heights are normalised, otherwise a 240-count bar and a 24-wide axis force
    # a scale of 1.3 px per unit and the whole chart collapses to a hairline
    polys = []
    for k in range(MOI + 1):
        n = counts.get(k, 0)
        if n:
            polys.append(bar(k - 0.40, k + 0.40, n / top, "#1D4ED8"))
    # the two reference heights, as thin bars so they read as marks on the axis
    polys.append(bar(ENGINE - 0.10, ENGINE + 0.10, 1.06, "#0F766E"))
    polys.append(bar(MOI - 0.10, MOI + 0.10, 1.06, "#B91C1C"))

    panel = dict(
        x=24, y=92, w=1352, h=392, plotw=1296,
        title="360 个最小优先策略：全部落在 11~13 级，参考是 24",
        note="横轴 = 阶梯 24 级里对上几级；纵轴 = 有多少个策略落在这个数上",
        bbox=[MOI - 14.0, -0.06, MOI + 1.4, 1.42],
        polys=polys, segs=[], marks=[],
        tags=[dict(at=[ENGINE + 0.30, 1.10], text="相位引擎 18/24（产品）", color="#0F766E"),
              dict(at=[MOI - 5.0, 0.66], text="MoI 24/24", color="#B91C1C"),
              dict(at=[MOI - 13.8, 1.20], text="柱高 = 策略个数（11 级 80 个、12 级 40 个、13 级 240 个）",
                   color="#334155")],
        foot="没有一个策略越过 13 级；产品里的相位引擎（18）比任何最小优先策略都更接近 MoI。",
    )

    fig = dict(width=1400, height=520, bg="#FFFFFF",
               title="最小优先这一族，整体不到参考",
               sub="policy_search.py --cost default --bands lifo,fifo,big-first,small-first,rings-first",
               panels=[panel])
    json.dump(fig, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("wrote %s" % OUT)


if __name__ == "__main__":
    main()

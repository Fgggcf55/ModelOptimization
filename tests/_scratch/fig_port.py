"""Figure: the decomposition running out of the shipped module, next to MoI.

Two plates of face 288 at the same scale.  Left: ``forgebridge.paving.decompose``
-- seventeen cells; the five reference cells it cannot make are framed in red and
both columns of the waiting verticals run to the top.  Right: the reference's own
eighteen cells, with the two verticals that stop at 55.8 in amber.

The point of the pair is that the port changed nothing: the plate on the left is
the plate the scratch replay gives, cell for cell, and the ladder still comes out
at eighteen of twenty-four rungs.  What the module adds is that the rows are
derived -- every opening's band middle, deduplicated by the segments it would cut
-- instead of predicted by the band walk.

    ./runtime/python.exe tests/_scratch/fig_port.py
    powershell -NoProfile -ExecutionPolicy Bypass -File tests/_scratch/render_fig.ps1 `
        D:/moi_capture/_oracle/fig_port.json `
        docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/img/module-vs-reference.png
"""

import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import replay as rp  # noqa: E402
import row_walk as rw  # noqa: E402
from forgebridge import paving  # noqa: E402

FIG = "D:/moi_capture/_oracle/fig_port.json"
LADDER = "D:/moi_capture/_oracle/k_ladder.json"
U0, V0, U1, V1 = 0.0, 1.5, 425.0, 75.0


def cell_polys(cells, fill, stroke, width=1.0):
    """One polygon per cell: a region's largest ring, or a plain face."""
    out = []
    for cell in cells:
        if isinstance(cell, dict):
            ring = cell["pts"]
        elif isinstance(cell, list):
            ring = max(cell, key=lambda r: abs(paving._area(r["pts"])))["pts"]
        else:
            ring = cell[:, :2] if cell.shape[1] > 2 else cell
        out.append(dict(pts=[[round(float(x), 3), round(float(y), 3)] for x, y in ring],
                        fill=fill, stroke=stroke, width=width))
    return out


def plate():
    region = ar.load(288)
    us = sorted(float(u) for u, _, _ in cm.VERTICALS)
    rows = paving.rows(region, us)
    cells = paving.decompose(region, us)
    got = set(paving.boxes(cells))
    want = rp.ref_boxes()
    missing = sorted(want - got)
    print("module: %d cells, rows %s, missing %d" % (len(cells), rows, len(missing)))
    for m in missing:
        print("  missing u %6.1f..%6.1f  v %5.1f..%5.1f" % m)
    return region, us, rows, cells, missing


def ladder():
    data = json.load(open(LADDER))
    keys = sorted((k for k in data if k[2:].isdigit()), key=lambda s: int(s[2:]))
    hit, diff = 0, []
    for key in keys:
        k = int(key[2:])
        e = data[key]
        region = rw.first_k(ar.load(288), k)
        us = sorted(float(u) for u in e["u"] if 1.0 < u < 424.0)
        rows = paving.rows(region, us) if us else []
        n = len(paving.decompose(region, us, rows_=rows)) if us else 1
        hit += 1 if n == e["cells"] else 0
        if n != e["cells"]:
            diff.append(k)
    print("ladder: %d of %d rungs, differ at %s" % (hit, len(keys), diff))
    return hit, len(keys), diff


def main():
    region, us, rows, cells, missing = plate()
    hit, total, diff = ladder()

    frame = dict(pts=[[U0, V0], [U1, V0], [U1, V1], [U0, V1]],
                 fill="#FFFFFF", stroke="#CBD5E1", width=1.2)
    holes = []
    for o in paving.openings(region):
        holes.append(dict(pts=[[round(float(x), 3), round(float(y), 3)]
                               for x, y in region[o["ring"]]["pts"]],
                          fill="#F1F5F9", stroke="#94A3B8", width=1.0))

    # left: the module's plan, every vertical run as far as it really goes
    segs_a = []
    boxes = paving.openings(region)
    for position, axis, phase in paving.plan(rows, us):
        if axis == "V":
            short = phase == "C"
            segs_a.append(dict(ax="v", at=position, **{"from": V0, "to": 55.8 if short else V1},
                               color="#B45309" if short else "#1D4ED8",
                               width=2.4 if short else 1.8))
        else:
            for a, b in paving.row_spans(boxes, [(u, V0, V1) for u in us], position, U0, U1):
                segs_a.append(dict(ax="h", at=position, **{"from": a, "to": b},
                                   color="#1D4ED8", width=1.8))

    frames = []
    for mu0, mu1, mv0, mv1 in missing:
        frames.append(dict(pts=[[mu0, mv0], [mu1, mv0], [mu1, mv1], [mu0, mv1]],
                           fill="#FEF2F2", stroke="#B91C1C", width=1.5))

    pan_a = dict(x=24, y=96, w=660, h=250, plotw=612,
                 title="产品模块跑面 288：%d 格" % len(cells),
                 note="横切由孔自己给出（15.7 / 55.8），竖切用参考的 12 个位置；不给\"谁等\"，两条整列都到顶",
                 bbox=[U0, V0, U1, V1],
                 polys=[frame] + cell_polys(cells, "#FFFFFF", "#E2E8F0") + frames + holes,
                 segs=segs_a, tags=[], marks=[],
                 foot="红框 %d 格都紧挨着 194.5 与 304.5：这两条竖切停不停，决定的正是它们的边界" % len(missing))

    # right: the reference, drawn as the pieces it is
    ref_faces = cm.reference_cells()
    segs_b = []
    for u, a, b in cm.VERTICALS:
        short = b < V1 - 1e-6
        segs_b.append(dict(ax="v", at=u, **{"from": a, "to": b},
                           color="#B45309" if short else "#B91C1C",
                           width=2.4 if short else 1.8))
    for v, a, b in cm.HORIZONTALS:
        segs_b.append(dict(ax="h", at=v, **{"from": a, "to": b}, color="#B91C1C", width=1.8))

    pan_b = dict(x=716, y=96, w=660, h=250, plotw=612,
                 title="MoI 参考：%d 格" % len(ref_faces),
                 note="同样 12 条竖切位置，只有 194.5 与 304.5 停在 55.8（琥珀）；横切断在 222..234.5",
                 bbox=[U0, V0, U1, V1],
                 polys=[frame] + cell_polys(ref_faces, "#FFFFFF", "#E2E8F0") + holes,
                 segs=segs_b, tags=[], marks=[],
                 foot="两块的差别就一件事：这两条竖切什么时候落下；落下之前，整列必然贯通")

    card = dict(x=24, y=372, w=1352, h=196,
                title="这一轮搬进产品的是什么",
                lines=[
                    dict(text="① 半平面切分（含孔）：paving.split —— 只接收位置与轴，不接收长度；切出两半，面积守恒，没有一片被同一刀切第二遍",
                         size=13.5, color="#0F172A"),
                    dict(text="② 行由孔给出：paving.rows —— 每个孔带的中线，按\"会切到哪几段\"去重。288 上直接得 15.7 与 55.8（row_walk 那 347 行带状机器给 55.82）",
                         size=13.5, color="#0F172A"),
                    dict(text="③ 四个相位：paving.plan —— A 不等的竖切 / B 上横切 / C 等的竖切 / D 其余横切；phase C 的长度是区域给的，不是传进去的",
                         size=13.5, color="#0F172A"),
                    dict(text="④ 数字没变：288 给 17 格、外接 13/18，与路线稿逐格相同；给了 wait={194.5, 304.5} 就是 18 格、18/18",
                         size=13.5, color="#0F172A"),
                    dict(text="⑤ 阶梯 %d/%d 级对上 MoI，差的 6 级是 %s；k=24 差的正是\"谁等\"那一格 —— 唯一还没闭合的输入"
                         % (hit, total, "/".join(str(k) for k in diff)),
                         size=13.5, bold=True, color="#B91C1C", gap=6),
                ])

    fig = {
        "width": 1400, "height": 592, "bg": "#FFFFFF",
        "texts": [
            dict(text="四相位搬进产品：数字一个没变", x=24, y=26, size=25, bold=True, color="#0F172A"),
            dict(text="同一条阶梯、同一个面：左格是模块自己切出来的 17 格，右格是 MoI 的 18 格。差别只在两条竖切什么时候落下",
                 x=24, y=64, size=14.5, color="#64748B"),
        ],
        "panels": [pan_a, pan_b],
        "card": card,
    }
    with open(FIG, "w", encoding="utf-8") as fh:
        json.dump(fig, fh, ensure_ascii=False, indent=1)
    print("wrote %s" % FIG)


if __name__ == "__main__":
    main()

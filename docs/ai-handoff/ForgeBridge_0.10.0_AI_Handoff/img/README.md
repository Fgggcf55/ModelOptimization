# 图索引

`docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/` 里全部图都在本目录。每张图注明生成脚本、看的是什么、以及它能证明的关键数字；脚本均在 `tests/_scratch/` 下，改脚本后重跑即得新图。

## 一、26 项回归的六张（`render_fig.ps1` 由 JSON 渲染）

| 图 | 脚本 | 内容与关键数字 |
|---|---|---|
| `policy-grid.png` | `fig_policy.py` | 360 个最小优先策略按"阶梯对上几级"分布，全压在 11~13 级（`{11: 80, 12: 40, 13: 240}`）；相位引擎 18 格、MoI 24 格。§56.3 的否证 |
| `module-vs-reference.png` | `fig_port.py` | 同比例两块 288：左产品 17 格（5 个红框是缺格），右 MoI 18 格；阶梯 18/24，差异 `[12, 15, 17, 18, 21, 24]` |
| `four-phases.png` | `fig_phases.py` | 四相位各一格，11 / 14 / 16 / 18 块；D 格 18/18。长度是区域给的，不是策略选的 |
| `ties-decide-not-score.png` | `fig_ties.py` | 左按切没切上色、右按分数上色；同色里既有切也有没切。§56.6 的边集否证 |
| `order-decides-extent.png` | `fig_order.py` | 同一批 14 个位置三种顺序：18 / 17 / 16 格（A 18-18-0、B 17-13-4、C 16-7-9） |
| `full-height-vs-reference.png` | `fig_cuts.py` | 上格 MoI 切集、下格全高竖切 16 格；红框缺 6 多 4 |

## 二、04 面板三张面

| 图 | 脚本 | 内容与关键数字 |
|---|---|---|
| `compare-04-three-faces.png` | `fig_compare04.py` | 面 288 / 42 / 155 各按自比例画 MoI / 我们 / 叠加；格数 18-18、30-30、14-14 |
| `compare-04-face42-zoom.png` | `fig_compare04.py` | 面 42 局部放大；唯一差异是 3.6 mm 的圆弧逼近弦（非真实切线） |

## 三、换零件：产品路径（`bench.py` 口径）

| 图 | 脚本 | 内容与关键数字 |
|---|---|---|
| `bench-three-parts.png` | `fig_bench3.py` | 三件 × MoI / 我们 / 叠加（平面线稿）：05 100 对 100、221 48 对 27、04 21 对 18 |
| `wire-three-parts.png` | `fig_wire3.py` | 三件线框总图（900 px，两列并排），同视角同尺寸 |
| `wire-05-honeycomb.png` | `fig_wire3_phone.py` | 05 单件线框，MoI 在上 / 我们 在下；两侧几乎同频（94/100 格重合） |
| `wire-221-stagger.png` | `fig_wire3_phone.py` | 221 单件线框；下半每个六边形多出斜线与短边（48 对 27，过切） |
| `wire-04-plate.png` | `fig_wire3_phone.py` | 04 单件线框；下半多出斜线与三角碎面（21 对 18，重合 0） |

手机端看图用 `wire-*.png` 这三张单件图：1000 px 宽、线宽 1.4 px。总图 `wire-three-parts.png` 的线宽 0.55 px，缩到手机宽度会重采样糊掉。

## 四、更早的历史图

| 图 | 脚本 | 内容 |
|---|---|---|
| `row-walk.png` | `pic_rows.py` | 行走向对账 3/4 命中（H41.6 是边缘不是行中） |
| `face288-model-vs-moi.png` | 早期脚本 | 面 288：MoI 18 格 / 我们 15 格 / 叠加对照（§56 之前的基线） |
| `plateG-match.png` | 早期脚本 | 完全对上的那块板（08 备份里的正例） |
| `wire-ngons.png` | 早期脚本 | n-gon 布线导出效果 |
| `nauo1-desk.png` | 截图 | 桌面版跑 NAUO1 的界面留证 |

## 五、逆向第 33 轮：14/19 的列位置（`06 §149`）

| 图 | 脚本 | 内容与关键数字 |
|---|---|---|
| `compare-33-columns-14-19.png` | `fig_r33.py` | 三条刻度共用 u 轴：MoI 8 点 / 7 格（步长 0.50794/7 = 130 mm）、我们改前 9 点 / 8 格、改后 8 点 / 7 格。红点全落在蓝点正中 ⇒ 实测 66.5 mm = 半个格。下方记 7×1 垂度 0.387 已过 0.5、倾斜 45.40° 被旧上限 45.0° 拒，而 MoI 自己发到 69.33° ⇒ `FB_REDIST_CAP` 45 → 70 |
| `compare-33-whole-hull4.png` | `pair_view.py` → 叠字 | 同一视角上下并排：上 ForgeBridge 1,748 三角 / 1,547 顶点，下 MoI 1,530 多边形（导出 n-gon），面数比 1.14×（门限 1.25×） |

`compare-33-whole-hull4.png` 由 `pair_view.py now9.glb plan 1000` 出图后叠加标签；`now9.glb` 用 `ours9.py 9 now9` 按当前默认重建（1,748 三角）。

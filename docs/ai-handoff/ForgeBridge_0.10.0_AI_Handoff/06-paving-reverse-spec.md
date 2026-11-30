# MoI 铺格的逆向规格（下一步实现依据）

本文件是「逐环一致」这件事的进度锚点。换会话、换人都从这里接。

## 一、现状（2026-11-29）

| 指标 | 值 |
|---|---|
| 正面平面格子（y=626.344） | 94 / 100 环完全一致（环数 100 = MoI 100） |
| 背面平面格子（y=639.044） | 50 / 98（环数 100，MoI 98） |
| 整件多边形数 | 1224（MoI 1222） |
| 代码 | `a1ea5dc`，全量 14 组 1026 项测试通过 |

已穷尽的参数空间（全部实测更差，勿再试）：相位平移 x/z/xz（42%/0%/0%）、统一 5 高格（14%）、按区间切（62%/35%）、竖线门控（63%/35%）。现状「只门控横线」最优。

## 二、关键结论：MoI 不是格线，是逐边贪心

反编译证据（REA 6.9.0 + Ghidra 12.2，`NMTLib.dll` sha256 `9168b9b5…`）：

- 入口壳 `IwPolyBrep::TessellateWithQuads` @ `0x1803c1a6c`：
  1. `param_2 != 0` 时调 `IwPolyMerge::CleanupCoPlanarFaces`（后处理，与分区无关）；
  2. 遍历所有 poly edge，若 `边长 > 容差`，按 `ceil(边长/容差)` **等弧长**插点，
     逐点 `IwPolyFace::MakeVertexSplitPolyEdge` 劈边 —— **采样是等弧长，不是角度**；
  3. 派发到面级函数。
- 面级本体 `IwPolyFace::TessellateWithQuads` @ `0x1803c2000`（5312 行）：
  - 调用 `GetCCWPolyEdge` / `GetCWPolyEdge` / `FindPolyEdgeBetween` 取候选邻边；
  - 调用 `IsConvexCorner` 取拐角**角度（度）**，且 `90° → 0`、`270° → 10` 归一化；
  - 打分并取最小：

```c
score = ((d1 + d2 + d3) / 3.0) * 30.0 / param_1 + a2 + a1;   // a1/a2 为归一化后的拐角罚分
```

其中 `di` 来自回调 `(**(*param_2 + 0x10))(param_2, 点, 端点)`。

伪代码落盘：`D:\moi_capture\decomp\tessellate.c`（入口壳）、`tessellate2.c`（面级本体）。

## 三、未解的关键未知

**那个回调的语义没还原**：可能是「到边界距离」或「到曲面偏差」。若为后者，说明本文件读到的只是打分的一部分，需继续挖。这是实现前必须先确认或绕开的点。

## 四、实现计划（`FB_GREEDY_PAVE`，默认关闭）

1. 在平面 uv 域上构建初始边界环（外环 + 孔环），全部顶点点集；
2. 逐边推进：候选 = 当前边沿 CCW/CW 的下一条边 + `FindPolyEdgeBetween` 找到的对边；
3. 每个候选按上面的公式打分，取最小者连一条新边；新边必须通过自交检查（对应 `AddToSpatialTree`）；
4. 走到闭合即得到一个格子；
5. 用现有 `_cut_lattice_cells` 的切点机制把新边落到三角网里（避免新顶点落在孔环上）；
6. 验收：`tests/_scratch/ring_match.py`，正面必须 ≥94（目标 100/100）、背面必须 ≥50（目标 98/98）才允许打开默认开关。

## 五、验收脚本（勿改）

```bash
runtime/python.exe -m forgebridge.convert D:/moi_capture/plate.stp out.fbx \
  --polygon-mode ngons --retain-ratio 1 --angle 12 --surface-angle 12 --overwrite
runtime/python.exe tests/_scratch/ring_match.py out.fbx \
  "C:/Users/12345/Documents/MoI批量导出/_current/05_前插模块蜂窝板.obj" 1000 626.344 639.044
```

注意 `--surface-angle 12` 不能省（否则圆角只采 2 段，正面少 2 格）。

## 六、推广（第 4 阶段）

参照件在 `D:/moi_capture/batch_rerun/`（01_左侧板 … 221_后面板蜂窝板 等 obj）。做法：逐件转换 → 逐层环度量 → 任何一件低于基准就回退。目标不是「这件对上」，而是「规则能覆盖不同孔位排布」。

## 七、221 / 04 全回退的根因：一个面把整件拖下水（2026-11-30，HEAD `07a2222`）

**基准**（`tests/_scratch/bench.py`）：05 `1224 面 / 147-201 (73%)`、221 `584 面 / 0-63`、04 `13243 面 / 0-56`。221 和 04 是"整件回退成稠密三角"，不是分区算法本身失效。

**根因链（221 已查到底）**：
1. 507 个面里只有 **1 个面无效**：65 环（1 外 + 64 孔），`BRepCheck_Analyzer` 判 invalid，留一法指向**环 1**。
2. `tests/_scratch/wire_probe.py`（本轮新增）量出真值：源面本身 valid，环 1（6.0×5.196 六边形孔）与外环的 `BRepExtrema` 间隙 **0.0100 mm**。
3. 外环 121 条边**全是圆弧**，12° 采样下有一条边的弦长 4.867 → 弦高 `R(1-cos θ/2) ≈ 0.077 mm` **> 0.010 mm**，重建的 polyline wire 从孔环里穿过去 → `make_face` 出来的面无效 → `BRepMesh` 一个三角都拿不到 → 整件 `cad_fallback_reason = "trimmed plane did not triangulate"`。
4. ~~把角度降到 3° / 1° 完全没用~~ **（本条已被第八节推翻：当时降的是 `--angle`，那是 MoI 源网角度，不是 CAD 采样角度。真正管用的是 `--surface-angle 3`，弦长立刻变短，面也正常三角化。）**

**已试并回退（别再走）**：在 `_grid_counts` 之后加一道 `_clear_trim_clearance`（对该边按参数区间减半、结果写进 `extras`，壁面靠 `_settle_sides` 同步）。弦 4.867→2.435 后**面本身确实不再相交**（报错从"没 triangulate"变成壁面告警），但立刻撞上矩形壁面网格的两堵硬墙：
- `side 2 sample/cell mismatch: grid 3, side 9, cells 2` —— 壁面的 `entry["cells"]` 没跟着 `counts` 走；
- 补上 `_settle_sides` 后变成 `shared edge disagrees with the CAD surface` —— 壁面是矩形域网格，长边加点会改变列数，对边必须在**同一位置**加同数量的点，否则 iso 曲线与边界采样点对不上。

**结论**：给外轮廓边加点，壁面矩形网格的等分约束是硬墙，不是再补一个同步能过的。代码已 `git checkout` 回退。

**下一步（按收益/风险排序）**：
1. **面级兜底**（推荐）：现在 `tessellate` 里一个面抛 `UnsupportedSurface`，整件 507 面一起退回稠密三角。改成该面单独回退（原始 CAD wire 的 `BRepMesh`，或平面内多环三角化），221 的 584 面就该回到 1200+，04 的 13243 也会掉下来。这一条不动壁面网格，风险最低。
2. 加点时让受影响的壁面放弃 grid、走 `plane` 分支（它本来就是可展开的带），代价是那一圈布线变粗。
3. 把孔环沿法向挪 0.08 mm 绕开 —— 偏离 CAD，不建议。

**测量注意事项**：判断"两条环是否相交"的叉积式容易写反。正确式：`t = ((b0-a0) × s) / (r × s)`、`u = ((b0-a0) × r) / (r × s)`（`r` = 第一条环的边向量，`s` = 第二条环的边向量）。写反时交点在**反向延长线**上也算命中，一次会报出十几个孔"相交"（本轮就踩了这个坑，白烧了两轮）。

## 八、细化重试 + 0/63 的真正来源（2026-11-30 第二轮）

### 8.1 已落地：`tessellate` 失败后按半角重采样（`app/forgebridge/cad_cells.py`）

`tessellate` 现在是个薄壳，真正干活的是 `_tessellate_once`。任何 `UnsupportedSurface` 只要不像预算/记录问题（`_refinable`），就把角度折半重跑**整件**（`REFINE_FLOOR=1.0`，最多 3 轮），成功后把 `angle_refined_from_deg` / `angle_refined_by` 写进 `cad_parameters`。用 `FB_NO_REFINE=1` 可完全关掉，行为与 HEAD `07a2222` 逐字节一致（584 面、同一个 fallback 原因）。

必须重跑整件而不是单面：每个面都和壁面共用边界采样，只有整件重采样才能保证两侧仍然对上。

221 的重试链：`12° → (trimmed plane did not triangulate) → 6° → (同上) → 3° → 成功`，用时 14.6 s，`cad_fallback_reason` 消失，面数 584 → **593**（ref 563）。

### 8.2 修正：`python -m forgebridge.convert ... --surface-angle 3` 才是对的旋钮

`--angle` 是 MoI 源网格角度，`tessellate` 的 `settings` 来自 `--surface-angle`（`convert.py:20` 的 `surface_settings`）。第七节第 4 条据此作废。

实测：`--surface-angle 6` 时面已经不再 invalid（`[wire] invalid face` 计数 0），但仍报 `trimmed plane did not triangulate`；`--surface-angle 3` 才彻底通过。

### 8.3 0/63 不是回退造成的，实测有三条独立原因

1. **几何本身就比参考件大 0.07–0.09 mm**。回退版和细化版都是 `64.00 × 12.70 × 63.98`，ref（MoI 的 obj）是 `63.91 × 12.70 × 63.92`；z 上限 128.937 vs 128.868。参考件是 MoI 用弦逼近出来的，比真值小，这个差值两条路径都在，**与重试无关**。
2. **层分桶装不进去**。ref 在 `axis 2 level 96.970` 有 10 个面（每个 3.00×12.70，合计 381 mm²）；我们的同一批面在 **97.04**（10 个面 / 381.5 mm²），差 0.07 > `ring_match_auto.py` 的 0.05 层容差，于是打印 `ours 0`。不是缺面。
3. **分区本身也不一样**。两个大面：`291.640` 我们 32 环 / ref 27 环；`304.340` 我们 **13** / ref **26**（正好一半）。

### 8.4 已证伪：不是"正反面 UV 镜像"

原来的猜测是反面平面的 UV 轴与世界轴镜像，`reverse` 只翻了相位没翻坐标。实测（`tests/_scratch/pave_frame.py`，本轮新增）两个 64 孔面的 frame 完全一样：

```
face 3: reverse=False  origin [18.8283 23.0284  6.5]  X [1 0 0]  Y [0 1 0]
face 5: reverse=True   origin [18.8283 23.0284 -6.2]  X [1 0 0]  Y [0 1 0]
```

所以坐标系不是原因。真正的来源见第九节：`_opening_lattice` 用**顶点均值**当孔心，而同一个六边形在两个面上被切成 7 个点和 8 个点，均值就差了 0.232 mm。

### 8.5 测量口径的坑（重要）

`ring_match_auto.py` 比的是"环的顶点集合完全相同"（0.001 mm 舍入）。只要我们的弦采样和 MoI 的不一致，**边界带圆弧的面永远判 0**，跟分区好坏无关。所以：
- 判断 221/04 的分区质量，先看**环数量和面积直方图**，不要只看 identical；
- 要让 identical 有意义，采样角度必须和 MoI 对齐（或反向工程出它的逐边点数），这也是 8.4 修完之后仍要面对的一层。

`tests/_scratch/ring_why.py`（本轮新增）就是干这个的：按最近质心把两边的环配对，打印顶点数 / 面积 / 面积比，一眼看出是"相位偏了"还是"切多了/切少了"。

## 九、221 的蜂窝面此前根本没被分区（2026-11-30 第三轮）

### 9.1 孔心必须用面积质心，不能用顶点均值

`_opening_lattice` 原来写 `h[:, 0].mean()`。同一个六边形孔，在一个面上被切成 7 个点、在另一个面上切成 8 个点，顶点均值就偏 **0.232 mm**（`[lattice] ... at (-17.000, -17.000)` vs `(-17.000, -17.232)`）。格子线整体偏 0.232 之后不再"碰到"孔，`_line_spans` 的 `touches()` 全部为假，横线被整条丢掉，两行单元合并成一格——这就是 `304.340` 只有 13 环（ref 26，正好一半）的机制。

改成 `_ring_centre()`（shoelace 面积质心，对这个多边形精确、与采样密度无关）后，两个面推出**完全相同**的 `pitch 6.500 x 13.000 at (-17.000, -17.000)`。

### 9.2 更大的问题：`_plane_groups` 因为 2 个单元丢掉了整面

修好孔心之后 `[groups]` 仍然打印 `none: face stays whole`，即 **221 的两个蜂窝大面从头到尾没有被切成单元**，一直是一整张面，剩下的 574 个面几乎全是六边形壁。原因：

```
[closes] 46 cells, 827 tris, broken 91 in 2 cells [(38, 29), (53, 693)]
```

46 个单元里只有 2 个不闭合（91/827 = 11% > 10% 阈值），整面就退回稠密三角。和第七节"一个无效面拖垮 507 面"是同一个模式的第二次发作。

两类不闭合，两条修法：

1. **掐点**：单元在四条切割线的交点上与自己相接，三角形是一个 label、边界却是两个环。用 `_edge_components()` 按**共边**（不是共点）拆开即可。
2. **单元把孔围在中间**：边界是两条环（外环 + 孔环），一个面装不下。`_halve_cell()` 按 MoI 的规则在该孔自身的中高处（`min + 0.4*ptp`）把它切成上下两半，两半都能闭合。

现在：`[closes] 48 cells, 827 tris, dropped 0 cells`，两个面都是 48，`polygons` 574 → **644**，`cad_fallback_reason` 为空。

### 9.3 仍然 0/63，但已经不是"没分区"

```
axis 1 level 291.640  ours 48  ref 27
axis 1 level 304.340  ours 48  ref 26
axis 2 level  96.970  ours  0  ref 10   （我们的同一批面在 97.04）
```

按面积直方图看，两边的**基本单元已经一致**：都是 `6.5 x 13`、面积 38、22 个顶点的超胞。差别在 MoI 会把其中若干相邻超胞**并成长条**：

```
ref : 139 120 113 97 96 94 79 58 52 39 38x11 29 24 23 1 0   (27 环)
ours: 57 41 40 39 38x23 37 36 30 26 25 24x2 20x2 19 ...      (48 环)
ref 的长条：49x6 6x43 42x6 34x6 6x34 6x32 6x28
```

也就是说 221 的 MoI 铺格**不是纯格子**：在孔阵列的边界上它把整条带子并成一格。这一步没做，所以 48 ≠ 27。`FB_VERT_GATE`（把竖线也门控）试过：48 → 44，分数不变，不值得。

### 9.4 下一次的两个入口（按收益排序）

1. **长条规则**：ref 的 7 条长条都贴着孔阵列的外沿（49x6、6x43、42x6…）。查法：拿我们的 48 个单元和 ref 的 27 个按面积质心配对，凡是"我们 2 个以上单元落在 ref 同一个环里"的，就是该并的地方；把并法总结成规则（现在是 `_line_spans` 的门控），再看 48 能不能落到 27。
2. **identical 还是 0 的口径问题**：把同位置的单元逐个比顶点，偏移是**常数 0.105 / 0.07**（形状、顶点数 22 全同）。这个常数来自 `ring_match_auto.py` 用**包围盒 min 对齐**，而我们的外轮廓按弦采样、MoI 的参考件按内接弦逼近（63.99 vs 63.91）。要么换成按孔心对齐，要么把外轮廓的弦采样对齐 MoI，否则 identical 这一项对 221 永远没有意义。

### 9.5 本轮新增的诊断脚本

- `tests/_scratch/pave_frame.py`：打印每个多孔平面的 frame（origin / X / Y）、UV 跨度、格子参数、换算到世界的线位置。8.4 的证伪就靠它。
- `_plane_mesh` / `_plane_groups` / `_cut_lattice_cells` 里的 `FB_WIRE_DEBUG` 打印已收敛成单行：`[lattice]`、`[cuts]`、`[closes]`、`[groups]`。

## 十、221 的铺格不是格子；04 根本没进 CAD 路径（2026-11-30 第四轮）

### 10.1 「长条规则」不成立，221 必须走贪心（§四）

上一轮第九节留的第一入口是「把相邻超胞并成长条」，我用 `tests/_scratch/strip_pairs.py`（本轮新增）把 ref 的 27 个环按面积质心与我们 48 个单元配了一遍。结果推翻了那个假设：

ref 这一层的 27 个环按形状分成三类（六边形孔 6.0 × 5.196，面积 23.4；超胞 bbox 84.5）：

| 类 | 数量 | bbox | 顶点 | 面积 | 每个格子含孔 |
|---|---|---|---|---|---|
| 竖超胞 | 11 | 6.50 × 13.00 | 22 | 37.7 | 2 |
| 横超胞 | 5 | 13.00 × 6.50 | 20 | 37.7 | 2 |
| 长条 | 7 | 34.5×6.5 / 42×6.5 / 49.5×6.5 / 6.5×43 / 6.5×34 / 6.5×32 / 6.5×28 | 44–67 | 79–139 | 5–6 |

三点结论：

1. **37.7 = 84.5 − 2×23.4**，即每个格子正好含两个孔。这条对竖/横两类都成立，长条不成立（34.5×6.5 的条含 5–6 个孔），所以「每格两个孔」不是 MoI 的规则。
2. ref 的横超胞（13.00 × 6.50，20 顶点）中心就在**我们竖线的延长线上**（x = −239.29、−245.79 正是我们 6.5 列的边界），也就是说同一行带里竖向接缝是**隔列错开的**（running bond）。我们的 lattice 只会产出 6.5 × 13 一种形状，**结构上造不出横超胞**，所以 221 不可能靠调整格子参数对上——这是第九节之后的新结论。
3. 长条只出现在孔场边缘和行带上，长度不等、含孔数不等，符合「按 §二 的打分函数贪心走边、走到闭合为止」的行为，不像任何可读出的计数规则。**把它当规则拟合就是拟合噪声。**

因此 221 的路线只剩 §四 的 `FB_GREEDY_PAVE`。它实现前仍卡在 §三 那个回调语义上，但有一个可以立刻用的判据：用 ref 的 27 个环当 oracle——贪心跑出来必须是 11 竖 + 5 横 + 7 长条，面积分布对上才算回调猜对。

### 10.2 04 的 13243 面不是分区算法失效，是 4 个面把整件踢出了 CAD 路径

`bench.py` 里 04 一直是 13243 面 / 0-56，报告里却是 `method: "unchanged"`、`primitives: []`、**没有** `cad_fallback_reason`——看上去像「没触发分区」而不是「分区失败」。实测链路：

```
prepare_scene(p04) -> mesh_document -> capture(shape, faces, candidates)
                       cad_faces 398, missing 0
                       len(cad_surfaces) == 0        <-- bind 从未被调用
```

`capture` 第一行就是 `_faces(shape)`，而 `_faces` 只要遇到一个不满足「曲面面 = UV 矩形域、四条边都是等参线」的面就抛 `UnsupportedSurface`，`capture` 的 `except CAD_CANDIDATE_ERRORS: return` 把它整个吞掉，于是 398 个面一个候选都没留下，`simplify_glb` 侧 `wiring` 为空、直接 `return report`（`simplification.py:344`），最后落到 `bounded_planar_regions_with_trimmed_outlines` 出 13243 个多边形。

4 个坏面（`tests/_scratch/face_scan.py`，本轮新增，一条命令列出来）：

```
face   2  cone      wires 1  uv [[-0.091, 3.233], [-1.318, 0.0]]   bspline 偏离 1.31
face   3  cylinder  wires 1  uv [[0.0, 6.283], [-6.0, 0.0]]        bspline 偏离 0.0499
face  38  cone      wires 1  uv [[3.683, 5.742], [-0.413, 0.0]]    bspline 偏离 0.412
face 398  cylinder  wires 2  uv [[-1.571, 4.712], [-15.0, -0.2]]   4 段 bspline 偏离 1.3–2.3
p04.stp: 398 faces, 4 refused (3 x trim cuts the UV rectangle, 1 x interior trim on curved face)
```

对比：`back_plate.stp` 507 面 0 refused、`plate.stp` 1009 面 0 refused——**所以任何面级兜底对 05/221 都是完全惰性的**，动它不会碰已经对上的两件。这是本轮最划算的一条。

### 10.3 算法：面级兜底只能在 UV 里做，不能拿回原始三角

直觉方案是「坏面就保留源网格的三角」。不行：`_tessellate_once` 结尾有

```python
if _boundary_signature(source, triangles) != _boundary_signature(p, t):
    raise UnsupportedSurface("CAD trim connectivity differs from the baseline")
```

而它只比**外边界**。保留源三角的面会在与铺格面共用的那条边上留下 T 型接缝：邻居按 `counts[key]` 等参采样，源三角用的是 BRepMesh 自己的点，两者不同，外边界检查却查不出来——会安静地产生裂缝。

可行的是「该面单独在 UV 域里三角化」：`_trim_rings` 已经能给出每个环的 UV 点，`samples` 又是全局共享的，所以边界点天然和邻居一致；用 earcut（单环）或 `BRepBuilderAPI_MakeFace(surf, wire)` + `BRepMesh`（多环，`_plane_mesh` 已有这条路径）三角化，再 `surf.Value(u,v)` 映回 3D、`D1` 求法向。改动点三处：

1. `_faces` 增加 `tolerant` 参数：逐面 try/except，坏面记 `sides=None`（平面是 `{}`、网格是 dict，None 天然不冲突）；
2. `_grid_counts` / `_order_sides` 里所有 `sides.values()` 都有 `if not sides: continue` 守卫，None 已兼容；要补的是 `_raise_paving_edges`（现在只跳过 `len(loops) < 2`，有 2 个环的曲面坏面会走进去调 `_plane_uv` 而炸）；
3. `_tessellate_once` 里 `sides is None` 走新的 `_trim_mesh`，`cad_runs` 记一种新的 run 类型（不能用 `plane_cells`，否则会被当成共面合并）。

验收：04 的 `polygons` 应从 13243 掉到 1–2 千，`cad_faces`/`missing_faces` 不变，05/221 逐字节不变（它们没有坏面）。

### 10.4 测量口径（第四条，仍未解决）

221 的外轮廓顶点数：ref 57、我们 91（凸包统计）。弦长分布 ref 0.13–5.78 / 我们 0.96–5.50，两边都不是等弧长。只要外轮廓的采样与 MoI 不同，`ring_match_auto.py` 的 `identical` 对 221 恒为 0，**任何分区改进都测不出来**。所以顺序必须是：先 10.3（04，有确定收益且可测），再解决外轮廓采样（§二 说 MoI 是 `ceil(边长/容差)` 等弧长，而我们是角度），最后才是 greedy。

## 十一、04 进入 CAD 路径了：面级兜底落地（2026-11-30 第五轮）

### 11.1 结果

```
bench.py
05  1224 面  147/201 (73%)      ← 逐字节相同
221  644 面    0/63  (0%)       ← 逐字节相同
04  5769 面    0/56  (0%)       ← 13243 → 5769，method 变成 cad_iso_cells_with_planar_trim_outlines
```

04 的环数 5769 vs MoI 参考 4814（quad 3780/3667、ngon 177/379、三角 1812/768），
顶点 16256 vs 8088。分数仍是 0/56，但**层高终于对上了**：

```
axis 1 level 289.840  ours 21  ref 18
axis 1 level 292.340  ours 45  ref 32
axis 2 level  59.370  ours  6  ref  6
```

（上一轮 04 是 13243 面，这三条线一条都不存在。）`identical` 仍是 0，和 221 同一个
口径问题，见 10.4。

05/221 的输出 md5 与改动前**完全一致**：两件都是 0 refused 面，`tolerant` 分支对它们
一次都没进。

### 11.2 一个必须记住的坑：`TopTools_IndexedMapOfShape` 会丢方向

把 `_faces` 拆成 `_face_loops` + `_domain_sides` 之后，坏面从 4 个涨到 **107 个**，
全是「incomplete rectangular domain」。原因：新代码用 `edges.FindKey(key)` 把边取回来
再做 `BRepAdaptor_Curve2d(edge, face)`，而这张 map 按 TShape 建索引、**同一 TShape
只存一份**；周期面的接缝两侧是同一条边的正反两个方向，取回来时方向已经归一，两条
pcurve（u=0 和 u=2π）塌成一条 → `u=0` 侧永远空 → 3 个 side。

修法一行：`edge.Oriented(TopAbs_REVERSED if reversed else TopAbs_FORWARD)`，方向从
loop 里带过来。修完 107 → 4，与改动前完全一致。

### 11.3 `MakeFace(surf, wire) + BRepMesh` 这条路彻底死掉

`tests/_scratch/trim_probe.py`（本轮新增）把 4 个坏面逐个试了一遍：

```
face   2  cone  rings 1  uv span [3.324, 1.315]  makeface: valid=False no triangles
face   3  cyl   rings 1  uv span [6.192, 6.000]  makeface: valid=False no triangles
face  38  cone  rings 1  uv span [2.059, 0.412]  makeface: valid=False no triangles
face 398  cyl   rings 2  uv span [6.087, 14.80]   makeface: valid=False no triangles
```

四档挠度（1e4→1）一个三角都不出。原因不是采样点不在面上（它们就在面上），而是
**wire 跨过了参数接缝**：接缝处同一条 3D 边在 UV 里是两条，OCCT 建面时无法决定归属，
面 invalid。所以在 UV 平面上建面这条路对周期面同样不通——除非先把 UV 展开。

### 11.4 落地实现：UV 展开 + 平面域三角化 + 只切内部边

`_trim_mesh(surf, bounds, reverse, loops, samples)`：

1. `_surface_uv`：把每个边界样的 3D 点投影到 (u,v)（`GeomAPI_ProjectPointOnSurf`），
   逐点把 u/v 拉到前一点的同一分支（周期面），再把内环整体平移到外环所在分支。
   不展开的话，一个 2π 的带子投影出来是「锯齿」，UV 面积 0.028（真实 37）。
2. 展平后在 `gp_Pln(0,0,0,Z)` 上用 `MakePolygon` + `MakeFace` 建平面域（多环走
   `maker.Add`，即 `_plane_mesh` 那条已验证的路径），`BRepMesh` 取三角。
3. `_split_long`：按**弦高**（UV 中点映回曲面 vs 3D 弦中点）逐轮二分。
   - 只切 `uses > 1` 的边（域内部边），**域边界永远不切**。第一版没这条守卫，
     边界的加密点邻居不认识，04 直接 1237 条开边、`_boundary_signature` 报
     「CAD trim connectivity differs from the baseline」。
   - 按「被标记的边数」做 1/2/3/4 分裂，共享边的中点复用同一个新点，天然协调。
4. 边界节点用**原始 sample 点**覆盖回去（UV 最近匹配，1e-7 容差），不是 `surf.Value`
   重算——否则坐标差一个舍入位，`_append_face` 的 `_coordinate_key` 认不出来，墙就
   焊不上。
5. 法向 `_surface_points`（`D1` 叉乘，`reverse` 反号），逐三角按 `cross·n` 定向，
   退化三角丢弃。

`cad_runs` 记 `["trim", n]`；`topology._cad_layout` 把它加进白名单并落到 `else` 分支
（和 `pole` 一样走 `build_topology` 通用合并，不会被当成共面单元读回）。

### 11.5 剩余的那点开销：整周圆柱的接缝三角

4 个坏面都是**小特征**：face 3 是 r=1.65 的整周圆柱（3.3×3.3×6），face 398 是
r=1.25 的通孔壁（2.5×2.5×14.8），face 2/38 是 2–3 mm 的锥面。

整周圆柱展开成矩形后，左右两条边是**同一条 3D 线**，但平面域里是两个独立边界，
三角化会横跨整个矩形。那种三角在 3D 里是一条穿过圆柱的弦，弦高 = 2r，于是弦高判据
一直要求细分：face 398 一路从 122 涨到 **3446** 个三角（0.26 mm 网格），四个面合计
3688，占 04 输出的一半。

本轮的止血办法是给每个 trim 面一个预算上限 `4 × 边界点数`（`_split_long(cap=)`），
face 398 落在 816，四个面合计 1058。剩下 1812 个「三角多边形」对参考的 768。

真正的修法是**整周带子按 u 分条的结构化网格**（沿 u 生成列、沿 trim 的上下包络生成
行，接缝处首尾列焊成同一圈顶点），这就是 §四 的 paving 本身；它和 221 的 greedy
是同一套机器，留到那一步一起做。

### 11.6 下一轮入口（更新）

1. **结构化带子网格**（11.5）：能把 04 从 5769 压到接近 4814；同时对 05/221 惰性。
2. **外轮廓采样对齐**（10.4）：221 与 04 的 `identical` 都卡在这里，先做这个才能测出
   任何分区改进。
3. **221 greedy**（§四 / 10.1）：ref 27 环 = 11 竖超胞 + 5 横超胞 + 7 长条。

## 十二、采样口径已对上；trims 面按 u 切条（2026-11-30 第六轮）

### 12.1 10.4「外轮廓采样不一致」被证伪

`tests/_scratch/arc_count.py`（本轮新增）把参考件读进源几何的坐标系（`ref` 与
`p04` 的 frame 差 **0.000 mm**；`221` 需要一次轴向旋转，用 24 个带符号置换打分求出来，
median 点距 0.697），然后对**每一条圆弧边**数参考网格落在该圆上的顶点数：

```
edge   radius   length    sweep   ours   ref    len/ref
503    32.000   17.373    31.107  3      4      4.343
...                              (ours = 段数, ref = 点数 = 段数 + 1)
edges paired 12, identical counts 4        <- 4 条是「点数 = 段数+1」的同一件事
```

即 `_curve_count` 的 `0.95 × angle` 恰好落在 **11.25° = 360/32**，与 MoI 逐边一致。
`tests/_scratch/ref_cyl.py`（本轮新增）进一步给出参考件对**整周圆柱**的取向：

| 半径 | 高 | 参考多边形 | 结论 |
|---|---|---|---|
| 0.8 / 1.025 / 1.1 / 1.25 / 3.0 / 4.75 / 11.2 / 29 / 32.25 | 2.2–12.7 | **32** | 任何整周圆一律 32 列 |
| 1.65 | 6.0 | 64 | 32 列 × 2 行 |
| 2.0 | 90° 弧 | 8 | 8 列（= 32 × 90/360） |
| 3.6 | 305° 弧 | 28 | 28 列 |

所以 04 那 4 个坏面的目标是 **32 个四边形**（1 行），不是 308 个三角形。§10.4 里
「ref 57 / ours 91」那条是**凸包顶点统计**的产物，与逐边采样无关，作废。

### 12.2 结构化带子：缝合两条轮缘，撞上 1 µm 的缝（未采用）

先按 §11.5 的想法写了 `_band_mesh`（两条轮缘按 u 归并、逐段缝合，四个角都是边界样点）：
面 3 出 `[band] 38 + 33 rim nodes, 68 cells`，比原来的 91 个三角少，但
`_boundary_signature` 报 4 条开边 —— 两条几何线段、每侧各算一条，端点相差 **~1 µm**。
原因是同一条 3D 接缝线在两个面的 CAD 里是**两条不同的 edge**，各用各的 `samples`
算参数，band 用原始样点、trim 面用 `surf.Value` 重算，1 µm 的差就落在
`_coordinate_key` 之外，焊不上。

这条路要继续，必须让**边界节点只从 `samples` 取值**（不能有任何重算），并把接缝两侧
统一到同一个 `samples` 数组；工作量与收益（面 3：91 → 68）不成比例，本轮先放弃。

### 12.3 落地：trim 域按 u 切竖条（`_trim_mesh` v2）

保留「UV 展开 + 平面域三角化」的骨架，把域**先切成竖条再逐条三角化**：

- `_cut_columns`：只在「竖直线与 trim 的交点全部落在 trim 自己的顶点上」的列切。
  这是一条硬要求——切出来的边界点若不是样点，就是邻面认不出的 T 型接缝；同时
  **不切任何内孔的 u 区间**（内孔必须整块留在一个条里，才能当第二个 wire 加进去）。
- `_slab`：`Sutherland–Hodgman` 两半平面裁剪。出/入边要按**边的走向**选 `low`/`high`
  （第一版一律取 `high`，裁出零宽的退化环，`BRepMesh` 一个三角都不给）。
- `_trim_domain`：单个域 `MakePolygon` + `MakeFace` + `BRepMesh`（从 `_trim_mesh` 原样拆出）。
- 逐条失败就**并到下一条**（末尾失败则向前吞并一条），所以某条太薄不会毁掉整个面。
- 相邻墙去重：`np.unique` 会给出两个相差 2e-7 rad 的「同一列」，零宽条必失败——按
  `span × 1e-3` 合并。

结果：

```
face  398  22 columns  122 -> 308 triangles        （原 816）
face    2   0 columns   48 -> 126                  （轮缘上下两串样点不共列，切不动）
face    3   0 columns   69 ->  91
face   38   0 columns   25 ->  25
trim 合计            1058 -> 550
bench：04 5769 -> 5249 面；05 1224 / 221 644 与改动前 md5 逐字节相同
```

四个 trim 面里只有多环的 398 切得动：它的上下两条轮缘是同一半径的整圆，样点列大部分
重合；面 2/3/38 的上下轮缘是**不同的 CAD 边**，各自采样，u 列基本不重合，所以一条都
切不了 —— 这正是 308 而不是 64 的原因。

### 12.4 下一轮入口（更新，按收益）

1. **整周带子的轮缘按同一组 u 采样**：现在上/下轮缘各用自己那条 edge 的
   `_parameters`，所以 `_cut_columns` 只能命中 22/32 列。改成「沿曲面的 u 等分取
   iso 曲线、把两侧轮缘都按这组 u 定位」，四个 trim 面就都能切成 32 条，
   04 的三角该落到 64–70，面数接近 4814。这是 12.3 的直接续做，风险低。
2. **221 greedy**（§四 / 10.1）：ref 27 环 = 11 竖超胞 + 5 横超胞 + 7 长条。
3. **05 背面 50/98**：正面 94/100、背面 50/98，两面我们各出 100 环而 MoI 背面只有
   98 —— 少的两环是 MoI 在背面把两对格子并掉了。这是同一套 paving 的另一处表现。

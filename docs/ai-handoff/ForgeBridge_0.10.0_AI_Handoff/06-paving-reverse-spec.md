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

### 8.4 下一步的第一嫌疑人：两片蜂窝面的格子相位不一致

`FB_WIRE_DEBUG=1` 新增的 `[lattice]` 行（`cad_cells.py` 的 `_plane_mesh`）打印出：

```
[lattice] 64 holes -> cell pitch 6.500 x 13.000 at (-17.000, -17.000)
[lattice] 64 holes -> cell pitch 6.500 x 13.000 at (-17.000, -17.232)
```

两个 64 孔面是同一块板的正反面，节距一致但 **z0 差 0.232 mm**，`_paving_shift(reverse)` 只做整节距/半节距的翻转，解释不了这个 0.232。这两个面在打分里正好是 32/27（多切）和 13/26（少切一半），方向相反，符合"一片的格子算歪了"。查法：`_opening_lattice` 吃的是 `_plane_uv` 给的**面自身 UV**，反面平面的 UV 轴与世界轴是镜像/旋转关系，`row_z`、`x0` 都在那个坐标系里取，`reverse` 只翻了相位没翻坐标。建议把格子推导搬到世界坐标（或对反向面显式镜像 `x0/z0`），再回头看 304.340 是不是回到 26。

### 8.5 测量口径的坑（重要）

`ring_match_auto.py` 比的是"环的顶点集合完全相同"（0.001 mm 舍入）。只要我们的弦采样和 MoI 的不一致，**边界带圆弧的面永远判 0**，跟分区好坏无关。所以：
- 判断 221/04 的分区质量，先看**环数量和面积直方图**，不要只看 identical；
- 要让 identical 有意义，采样角度必须和 MoI 对齐（或反向工程出它的逐边点数），这也是 8.4 修完之后仍要面对的一层。

`tests/_scratch/ring_why.py`（本轮新增）就是干这个的：按最近质心把两边的环配对，打印顶点数 / 面积 / 面积比，一眼看出是"相位偏了"还是"切多了/切少了"。

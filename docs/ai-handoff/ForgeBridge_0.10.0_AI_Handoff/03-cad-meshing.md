# 03　从 CAD 曲面到网格

## 为所选部件建立基础

只有显式转换部件、保存基础模型或整机导出需要补齐几何时，才会进入 `cad_source.baseline`。它读取一份 XBF，设置长度单位与可能的实例覆盖色，用 OCCT 得到该部件的基础三角网格，然后通过 `RWGltf_CafWriter` 写局部 GLB、归一化坐标、做结构校验，同时尝试绑定可重采样的 CAD 形体。v2 部件基础值为 **0.1 mm 线性偏差、12° 角度偏差**，这两项控制后续计数的基准密度。直接整文件 CLI 有独立的 `--linear`、`--angle` 参数。源码见 `cad_source.py:180 · baseline`、`meshing.py:5 · mesh_document`、`glb.py:12 · normalize_axes`。

基础网格承担三个任务。它给保留比例提供分母，给普通三角网格减面提供输入，也给 CAD 重采样结果提供连通性对照。因此首开显示 7 个 CAD 面的把手，在第一次转换前没有可用的基础三角面数。

### 缺面、接缝和精度

`BRepMesh_IncrementalMesh` 采用绝对线性偏差，传给 OCCT 的角度以弧度表示。程序逐面检查是否存在三角剖分、是否为空，清理精确零面积的原生三角形。发现缺面时，局部重试依序考虑闭合曲面切分、精确 NURBS 重网格、完整圆锥扇形和精细裁剪平面。前两类尝试 1 倍和 0.25 倍线性偏差，圆锥用原偏差，精细平面用 0.025 倍。修复后的边再尝试共享边一致化，并在适用条件下检查修复实体的覆盖。另有针对 float32 退化、圆锥翻面和锥顶错误法线的专项处理。源码见 `repair.py:316 · recover_face`、`conformity.py:350 · conform_repaired_edges`、`coverage.py:42 · audit_repaired_solid_coverage`、`precision.py:205 · repair_float32_degeneracy`、`geometric_precision.py:96 · repair_quantized_cone_inversions`、`normal_correction.py:249 · correct_wrong_nappe_pole_normals`。

v2 基础流程在 `missing_faces` 或 `unresolved_witnessed_partial_faces` 非零时终止；结构校验还检查索引、数组、节点等。修复与采样覆盖是分条件执行的，合格输出仍需针对目标模型复核外观、公差和孔。源码见 `cad_source.py:180 · baseline`、`output_quality.py:359 · require_valid_structure`。

## 路线选择

对于可处理的三角 primitive，部件几何按下图生成。未选实例继续保留原有状态。

```mermaid
flowchart TD
    A["所选部件的基础几何"] --> B{"保留比例小于 1，或该部件选了四边/多边面布线？"}
    B -->|否| E["沿用基础网格"]
    B -->|是| C{"有匹配的 CAD 候选？"}
    C -->|是| D["曲面采样与校验"]
    C -->|否| F["普通网格减面"]
    D -->|通过| G["保存部件变体"]
    D -->|候选回退| F
    E --> G
    F --> G
```

布线方式自己决定密度：部件选「四边面和三角面」或「允许多边面」时，即使保留比例是 100%，也走曲面采样。MoI 没有保留比例，只有网格角度（默认 12°）；只靠角度决定段数，才是它那种布线。因此比例为 1 时自动角度取 12°，不取滑杆末端的 3°，否则会比 MoI 密得多。比例小于 1 时仍按比例换算角度，并继续用普通减面处理没有 CAD 候选的部件。源码见 `simplification.py:287 · simplify_glb`、`cad_cells.py:563 · tessellate`。

| 判断位置 | 通过后的动作 | 未满足时 |
|---|---|---|
| `cad_cells.capture` | 检查部件全部相关面的裁剪类型，以三角数和局部点集签名标记候选，压缩保存可恢复的二进制 B-rep | 全部为原生平面、曲面有极点或不受支持的裁剪等情况下，可能只得到基础网格 |
| `cad_cells.bind` | 只对单 primitive、带索引的三角网格，按三角数和点集签名绑定候选；同位置但歧义的候选不绑定 | 同一网格的多个材质 primitive 通常走普通网格路径，避免各材质边各自采样 |
| `simplify_glb` | 对可处理的三角 primitive，若有候选，并且 `ratio<1` 或该部件要布线（`cad_wiring`），尝试 `tessellate` | 捕获已枚举的候选几何异常后转普通减面；缺少候选时直接转普通减面。不支持的额外顶点属性、形变目标、蒙皮或动画等另按原样复制 |

候选资格按整个待处理几何判定。平面允许包含内孔，也识别经平面性检查的 B 样条或 Bézier 平面；非平面要求一个完整的矩形参数域、单裁剪环和四条独立等参侧边。斜切边、曲面内孔、退化极点、单侧分成多条裁剪边等会使该部件退出此路线。源码见 `cad_cells.py:174 · capture`、`cad_cells.py:206 · bind`、`cad_cells.py:125 · _faces`、`cad_cells.py:79 · _domain_side`、`simplification.py:287 · simplify_glb`。

### 覆盖到哪里

2026-11-27 在一套 20 MB 的通信设备装配（349 个实体、16,901 个面）上实测：单个面有 77.0% 可以走这条路，其余 20.9% 报「trim cuts the UV rectangle」、2.1% 报「parametric pole」、0.1% 报「interior trim on curved face」。但候选资格按整个部件判定，一个面不合格整件退出，所以最终只有 122 个实体（35.0%）真正走了曲面采样。

挡住的 62.5% 里，最常见的形态是矩形参数域的某条边被拆成两段共线裁剪边（圆柱端面切掉一角就是这样：`v=-4` 上先是 `u=6.283→4.712`，再是 `4.712→0`），而 `_domain_side` 要求一条边覆盖整条边。其次是带 B 样条边界的裁剪环。

这就是和 MoI 布线的主要差距。MoI 的网格器按任意裁剪域工作；我们目前只支持完整矩形参数域和平面。补齐它需要一个「参数网格 + 裁剪」的采样器：网格单元按裁剪环裁掉、边界点复用 CAD 边的共享样点，否则相邻面之间会裂开。这不是调参能解决的，属于下一步的网格器工作。

同等条件下对同一个零件（`one_55.stp`，20 mm 圆环件，6 个 CAD 面）做过同源对照：MoI 5 导出 130 个顶点 / 68 个面（63 个四边 + 两个 34 边 + 两个 35 边），本程序的多边面路线给出 128 个顶点 / 68 个面（64 个四边 + 四个 34 边）。布线算法本身已经对齐，差别只在覆盖率和是否被减面流程接管。



## U 型把手的 UV 采样

U、V 是曲面上的两个参数方向。它们在弯头上分别反映不同方向的曲率。只凭部件在整机里占多大，无法推算圆管沿截面应该留几段。

1. 先对 CAD 边取样。直线只要一个线段；圆弧根据扫角和允许切向变化选段，检查每段扫角是否严格小于 `0.95 × 局部允许角`。一般曲线按弧长取样并检查切向变化，必要时倍增段数。源码见 `cad_cells.py:223 · _parameters`、`cad_cells.py:241 · _curve_count`。
2. 在每个曲面方向的横向位置 `0、0.5、1` 取三条等参线，还要核对曲面法线转角。若启用小特征阈值，该方向上的局部段长严格小于 `small_mm` 时，放宽到 `max(基础角, rough_deg)`。这让细管的圆周可以更粗，而较长弯段仍受自己的条件控制。源码见 `cad_cells.py:301 · _axis_count`、`surface_settings.py:14 · angular_limit`。
3. 通过并查集同步矩形相对边的分段数，共享 CAD 边只产生一组样点；等价边取所需最大值。每个规则单元先产生两个三角形，并记录所属 CAD 面的 `grid` 区段；平面按轮廓（含内环）处理并标记为 `plane`。这些区段是后续恢复四边形和端盖的依据。源码见 `cad_cells.py:506 · _grid_counts`、`cad_cells.py:403 · _grid_mesh`、`cad_cells.py:343 · _plane_mesh`。
4. 自动模式以保留比例对应的角度开始。若几何估算超出 `ceil(基础三角数 × ratio) + 2`，先试 90°，可满足预算时二分搜索，直到区间不大于 0.25°。若 90° 仍无法达到目标，可以接受仍然比基础网格少的结果。手填角度跳过预算放宽；新网格若没有减少基础三角数则退出此路线。源码见 `cad_cells.py:563 · tessellate`。
5. 写回米制 float32 顶点，验证有限坐标、绕序相对法线的方向，再比较几何顶点连通分量数、欧拉示性数、非流形边数和有无开放边。接缝上的法线可以分裂，共享关系记入 `forgebridgeCadSeams`。这组指标针对离散拓扑，无法给出整个连续曲面的最大距离误差。源码见 `cad_cells.py:459 · _append_face`、`cad_cells.py:486 · _boundary_signature`。

### 怎么知道走的是哪一条路

已转换部件的 `surface_parameters` 非空，通常可以看到 `angle_deg`、`slider_angle_deg`、`budget_adjusted`、`grid_faces`、`plane_faces`。局部 GLB 的 primitive extras 中还会有 `forgebridgeCadRuns`、`forgebridgeCadSeams`、`forgebridgeCadParameters`。若实际尝试重采样后遇到受支持的异常，可以看到 `forgebridgeCadFallback`。如果一开始就没有可绑定的候选，两种证据都可能为空。本次 10 mm 半径球体就是这一情形，基础 1,844 个三角面，普通减面后为 184 个。

[下一篇　网格减面与微小结构](04-simplification.md)

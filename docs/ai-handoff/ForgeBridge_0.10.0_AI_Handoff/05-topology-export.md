# 05　多边面布线与导出

部件处理有两项彼此独立的决定。减面决定空间点及引擎三角网格；布线决定哪些内部边可以在建模软件里消失。改面型可以改变 FBX 的可编辑面数，同时沿用同一份减面几何。视口调用和 FBX 写出共用 `build_topology` 的布线逻辑。源码见 `topology.py:381 · build_topology`、`preview_geometry.py:60 · _polygon_geometry`、`fbx.py:331 · export`。

## 三种公开面型

| 界面选择 | `mode` | 部件处理 |
|---|---|---|
| 全三角面 | `triangles` | 使用输入三角形及其排列 |
| 四边面和三角面 | `quads_triangles` | 有 CAD 单元记录时优先恢复规则四边单元；普通三角网格只合并满足条件的相邻三角对，其余保持三角 |
| 允许多边面 | `ngons` | 恢复 CAD 曲面网格四边单元，在平面上提取尽可能完整的简单轮廓。可以得到 5、13 或更多边的面 |

底层 `MODES` 还有历史 `quads` 模式，旧式整文件 CLI 可用，但分组 UI 和 v2 部件规则只接受表中三种。历史模式通过共享边中点和三角形重心把每个三角形细分成 3 个四边面，会增加面数。源码见 `staged.py:133 · _rules`、`topology.py:322 · _all_quads`。

## 从三角形恢复可编辑边

**有 CAD 来源的规则曲面。** `forgebridgeCadRuns` 把三角形分成 `grid` 和 `plane` 段。`grid` 中两个三角形共享原 CAD 单元对角线，按记录恢复一个四边面。计算另一条对角线若会造成折叠，就保留原来两个三角面。四边单元可以有受检查的翘曲；端盖交给平面算法。管身绕圆周和弯头都需要若干片来表达法线变化。对实心把手，平端盖可以各是一块十三边面。源码见 `topology.py:433 · _cad_layout`。

**普通网格中的四边面。** 共享边两侧的三角形须形成凸四边形，点严格共面、法线插值能兼容更换对角线。还会排除边长比超过 10 或角小于约 10°、大于约 170° 的细长组合。这些门槛属于普通网格配对；不能据此推断所有 CAD 单元都必须严格共面。源码见 `topology.py:247 · _mixed`、`topology.py:198 · _acceptable_quad`、`topology.py:218 · _normal_field_compatible`。

**普通网格中的 N 边面。** 对恰有两面拥有且方向相反的公共边，先用面法线夹角 **0.05°**、float32 舍入量级的平面容差及法线插值筛选。对整个候选区域再做一次共面和着色场检查，避免许多近似平面沿圆柱慢慢合成一张面。程序提取外圈，检查简单轮廓与三角覆盖，移除合格的内部边及不再引用的内部点。带孔或不满足条件的区域沿已有三角边分割，然后尝试再次合并相邻合格区域；无法合并的三角形保留。带孔平面有 CAD 轴时优先尝试来自孔框中心的方向。该流程没有「最多五边」或「最多十三边」的规则，也没有求全局最少面数的最优性证明。源码见 `polygon_merge.py:134 · _plane_edges`、`polygon_merge.py:244 · _patch_deviation`、`polygon_merge.py:298 · _cut_candidates`、`polygon_merge.py:430 · _pieces`、`polygon_merge.py:539 · merge`。


带孔端盖若直接用它的外圈写成一个普通面，填充后孔会消失，这种情况下内外轮廓之间需要保留部分分割。凹多边形填充要依据其轮廓三角化；线框只显示多边形边界。把手端盖实例中，每个简单十三边面可填充为 11 个三角形，因此 143 个四边面与 2 个十三边面对应 `143×2 + 2×11 = 308` 个引擎三角形。

## 保存到 GLB 和 FBX

| 项目 | GLB | FBX |
|---|---|---|
| 实际写入 | 本程序将曲面几何写为 glTF 2.0 三角 primitive；可编辑 N 边轮廓不会成为标准 glTF 面元 | 自写的 FBX 二进制 7400 写出每个多边形的角点序列。末角索引以 `-index-1` 表示，法线可按面角写出 |
| 完整装配 | 共享部件变体只附加一次，偏移修正 accessor、bufferView、材质和纹理索引；实例节点按原父子关系引用 mesh | 从已组装的 GLB 取几何；按节点面型可拆出不同布局变体。材质 primitive 和几何节点可能增加文件节点总数 |
| 坐标 | 输出 Y 向上、单位米。Z 向上源数据在根应用 `(x,y,z) → (x,z,-y)`，局部平移毫米转米 | 顶点以米表示，`UnitScaleFactor=100`；重定位精度检查和可选 Blender 旋转辅助节点用于保持消费者的几何和装配变换 |
| 精度与边缘 | 硬边法线可能要求同一空间点在属性数组中出现多次 | 有 CAD 接缝记录时可共享控制点，同时保留不同面的面角法线。新多边面会检验消费者以 float32 读取时的退化和朝向 |
| 验证 | 查看 `file_counts.engine_triangles`，在目标引擎导入后按实例求和 | 查看 `polygons/quads/ngons/side_histogram`；用 Blender 回读真实文件检验可编辑面，用 Godot 检验最终三角面 |

全装配 GLB 的二进制按块组装并 4 字节对齐。FBX 的 Blender 兼容选项默认关闭，遇到特定近奇异欧拉旋转时才插入辅助节点。依赖节点路径的下游系统应同时核对父子关系和实际世界变换。源码见 `cad_export.py:88 · assemble`、`cad_export.py:33 · _append_part`、`fbx.py:150 · _weld_cad_controls`、`fbx.py:89 · _prepare_geometry_origin`、`fbx.py:290 · _BlenderRotationScene`。[glTF 2.0 图元规范](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html)

## 大件导出为何有时提前报限

`build_topology` 每次按 primitive 做资源预估。**CAD 铺格（`ngons` + `cad_runs`）按真实输出算**：面数取 run 列表声明出来的格子数（`plane_cells` 的 `cells` 长度、`grid` 的 `count/2`、其余按 `count` 封顶），工作内存取「最重的一个 run」而不是整个 primitive 的三角数，因为 `_cad_layout` 是逐 run 切片处理的、复制的是调用方传进来的位置数组以外的少量数据。其余路径仍按输入三角数保守估算。默认保护值为 300 万输出面、1600 万输出顶点、512 MiB 估算工作内存，三项都可用环境变量抬高：`FORGEBRIDGE_MAX_FACES`、`FORGEBRIDGE_MAX_VERTICES`、`FORGEBRIDGE_MAX_WORKING_MB`。历史全四边模式还需计算新增顶点。FBX 另对涉及四边混合／旧全四边的唯一几何累加预估，超过 600 万触发保护；该累加跳过三角与 N 边布局，并非所有整机导出一律限制 600 万三角面。GLB 容器总长须小于 2³² 字节。源码见 `topology.py:405 · build_topology`、`topology.py:405 · _cad_output_bound`、`fbx.py:170 · _check_polygon_budget`、`cad_export.py:88 · assemble`。

[下一篇　参数决策与实测对照](06-parameters.md)

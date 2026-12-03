# 12 MoI 逆向章程：从「面数接近」到「同一个细分器」（2026-12-03 起，三天一轮）

`06` 记的是**我们自己**的铺格从 3,216 面走到 1,778 面的全过程；`11` 记的是这两条自动化的
统筹与验收。这一份是**第三阶段**的章程：不再调参，改为把 MoI 自己的细分器逆向出来，
用同一份 STEP 比对，目标是「同一套输入 → 同一套输出」。

上一阶段停在 §115 的七条门限上，全部 PASS，但那是「我们的算法达标」，不是「和 MoI 一样」。
差别是具体的：23/26/27/28 四张面我们 22 列，MoI 5 列；它 481 个 n-gon 是一张**跨面 paving
网络**被切成 31 份，我们是逐面张量网格。要把这 248 面差额拿掉，只能照它的算法重写。

## 0 目标：怎么算「100%」

不能只喊一句「一样」。分四级，逐级可测，**本轮阶段目标 V2**：

| 级 | 判据 | 怎么量 |
|---|---|---|
| **V0 计数等价** | 整件三角面数与 MoI 差 ≤ 1%，且逐面多边形数相同 | `moi_per_face.py` + 我们的逐面账 |
| **V1 拓扑等价** | 逐面顶点数、边数、孔数、扇形/张量类型相同 | 顶点集按面绑定后比计数 |
| **V2 位置等价** | 逐面顶点位置最大偏差 ≤ 0.05 mm（容差内可配准） | 新探针 `parity.py`（最近邻 + 单面刚体配准） |
| **V3 索引等价** | 三角形连接关系逐位相同（允许整体重编号） | `parity.py` 的图同构检查 |

V2 是工程意义的「一样」：同一个面、同样多顶点、位置差在 MoI 自己的浮点噪声里。
V3 是数学意义的「一样」，只有把我们和它的三角形生成顺序也对齐才可能达到——那要求连
`TriangulatePlanar` 的耳切顺序都复刻，放在三天之后再看。

## 1 资产（都在这台机器上，别去下载）

| 资产 | 路径 | 说明 |
|---|---|---|
| 细分器 | `D:\Program Files\MoI 5.0 beta Jul-31-2024\NMTLib.dll` | sha256 `9168b9b5…bce05042`，9,168 个函数已反编译 |
| 驱动/导出 | `D:\Program Files\MoI 5.0 beta Jul-31-2024\moi_lib.dll` | sha256 `12d7f212…f478b335`，网格入口在里面 |
| 反编译语料 | `D:\工具\rea-moi\nmt-decomp\functions\` | 9,168 个 `.c`，按地址命名；索引 `decompile-index.json` |
| 名字语料 | `D:\工具\rea-moi\corpus_names.json` | 414 KB，RTTI/符号 → 地址 |
| 既有笔记 | `docs/…/decomp_note.md` | `IwPolyFace::TessellateWithQuads`（`0x1803c2000`）的状态机 |
| MoI 基准网格 | `D:\moi_capture\_oracle\hull4_moi.obj` | 1,530 面 / 61.7733 m²，已按面绑定 |
| 比对模型 | `C:\Users\12345\Desktop\USSnathonjames01assem.STEP` | 269 MB，存档在 `tests/runs/hull4/out/*.cad/<def>.xbf`，**别重载 STEP** |
| 我们的实现 | `app/forgebridge/cad_cells.py` | 唯一改的地方 |

`nmt-IwGrid.json`、`nmt-IwTess.json`、`nmt-SurfaceTracer.json`、`nmt-Tessellate.json` 是上一轮
按主题抓的 evidence，先用它们定位，缺什么再用 REA 现抓。

## 2 工具链

REA 6.9.0 在 `D:\工具\rea-cli`，三个限制已经踩过，全部写进包装脚本，不用再自己拼环境变量：

- **Node 必须 ≥ 22.23.4** —— WorkBuddy 自带的 22.22.2 会被直接拒，用 `D:\工具\node\node-v22.23.5-win-x64`
- **Ghidra provider 要求 64 位完整 JDK 25+** —— `jdk21` 会被判 `unsupported_version`（注意：
  带 jdk21 跑 `rea doctor` 会**报 ghidra healthy**，只有真去 decompile 才暴露，别信 doctor 那行）
- **路径必须全 ASCII** —— Ghidra 装在 `D:\工具\…`，它 Java 侧把这段解码成乱码：
  `Error parsing jar:file:/D:/????/ghidra/.../Generic.jar` → `Invalid script` → `execution_failure`。
  **junction 不管用**（canonical path 会解析回真名），必须**实体复制**：
  `D:\rea\ghidra`（866 MB，从 `D:\工具\ghidra\ghidra_12.2_PUBLIC` 复制）、
  `D:\rea\jdk25`（junction 够用，java.exe 本身不受影响）。要分析的文件若在中文目录里，
  也先复制到 ASCII 路径——`D:\Program Files\MoI 5.0 beta…` 是纯 ASCII，可以直接读

统一入口：**`./tools/rea.sh <子命令>`**（已 pin 好上面三项）。常用：

```sh
./tools/rea.sh decompile "D:\Program Files\MoI 5.0 beta Jul-31-2024\NMTLib.dll" 0x1803c2000 --format md
./tools/rea.sh function  "D:\Program Files\MoI 5.0 beta Jul-31-2024\NMTLib.dll" 0x1803c2000
./tools/rea.sh inspect-native-api "D:\Program Files\MoI 5.0 beta Jul-31-2024\NMTLib.dll" 0x1803c2000
./tools/rea.sh analyze "D:\Program Files\MoI 5.0 beta Jul-31-2024\NMTLib.dll"
```

第一次碰一个二进制会先导入 + 分析（分钟级），之后走缓存。**取证产物按主题落盘**到
`D:\工具\rea-moi\<主题>\`，别堆在临时目录——三天里每轮都要回来读。

## 3 已知：细分器是 `IwTess`，不是 `IwGrid`（2026-12-03 16:30 改过一次）

**先纠一个错**：我最初把 `IwGrid` 当成「跨面 paving」，实测它根本不是网格器。
`D:\工具\rea-moi\nmt-IwGrid\functions\` 的 39 个函数全是空间索引：`IwGrid::Setup3DDDA`（252 行）、
`Step3DDDA`（192）、`AddElement`、`FindVoxelsInBox`、`GetObjectsInBox`、`IwGrid2D::*`。
那是射线求交/碰撞用的体素加速结构，与细分之一行关系都没有。按它去逆三天会全落空。

真正的细分器在这三份语料里（**都已反编译，直接读 `.c`，不用再跑 Ghidra**）：

| 语料 | 位置 | 关键函数（行数） |
|---|---|---|
| `nmt-IwTess` | `D:\工具\rea-moi\nmt-IwTess\functions\` | `IwTess::OutputFacePolygons`（6,219）、`TriangulateFaceFastest`（3,136）、`TriangulateFace`（3,070） |
| `nmt-Tessellate` | `D:\工具\rea-moi\nmt-Tessellate\functions\` | `IwMeshContainer::TessellateIntoTriangles`（1,056）、`IwCurveCache::Tessellate`（978），另有 5,312 / 5,148 行的两个匿名大函数 |
| 既有笔记 | `docs/…/decomp_note.md` | `IwPolyFace::TessellateWithQuads`（`0x1803c2000`）的状态机：面栈后进先出、边按 `(平均边长 × 30/tol + 进出角)` 打分、切到边数 < 5 再 `TriangulatePlanar` |

推断的管线（**每一条都要用证据确认，不要当结论**）：

```
IwSurface ──► IwTess（按 tol 在参数域出网格）──► IwTess::OutputFacePolygons
          ──► IwPolyFace::TessellateWithQuads（多边形化 + 打分切分）
          ──► IwTess::TriangulateFace / TriangulatePlanar（出三角形）
```

### 3.1 「跨面」的两种解释都被测掉了，现在剩下一个矛盾

§114.3 量到的事实是真的：MoI 在四条 9.5 m 板边（72/80/70/100）上**一个顶点都没有**，
边 98 上只有一条 8.4 m、垂度 340 mm 的弦。两种解释，第一轮各测一条：

| 解释 | 判据 | 实测（`tests/_scratch/dihedral.py`） |
|---|---|---|
| ① 域合并：切线连续的面并成一张 | 共享边两侧法向夹角 ≈ 0 | **否**。23/26 的边 70 上 **69.44°**，23/27 的边 71 上 **83.98°**，27/28 的边 100 上 69.44°，24/25 的边 86 上 22.73° |
| ② 跨面 paving：格子网络跨过 CAD 边 | 同上，若失败则另找机制 | **无证据支持**。`IwGrid` 是 DDDA 体素空间索引（§3），不是铺格器 |

于是留下一个**必须解释的矛盾**：MoI 在那四张面上给了 5 列（每格 0.55 m²，~745 mm），
按这个密度它**必然**在边上落顶点；可是 `outline.py` 在同一批边上量到的是 0 个顶点。

三种可能，按可能性排序，第二轮逐个排除：

1. **探查器错**：`outline.py` 的「顶点投到边上、落在 0.05 mm 内才算」对 9.5 m 的边可能过严
   （OBJ 顶点精度、以及它把顶点按 5 mm 预筛）。把它改成「先按面绑定顶点、再取该面边界环」
   就能证伪，不需要新证据。
2. **MoI 的 n-gon 不是三角形边界**：`moi_per_face.py` 按最差顶点把三角形归到面，一个跨面
   三角形会被归给其中一张面，于是「面 24 只 1 个多边形」这类读数本身有偏。
3. **MoI 真在跨折角铺格**：若 1 与 2 都排除，那它在 69° 折角上确实不落顶点——那是它的
   已知行为（渲染优先、焊接交给下游），我们不该跟。

**第二轮的任务就是先排除第 1 条**。在排除之前，不要把「跨面」当结论写进任何实现。

## 4 每轮协议（一次只做一轮，做完必须留证据）

1. **选缺口**：从 §0 的四级里挑一个当前最差的量（V0 的逐面计数差、V1 的类型差…），
   写清「差多少、差在哪几张面」
2. **取证**：用 `tools/rea.sh` 读对应函数，把伪代码落到 `D:\工具\rea-moi\<主题>\`；
   结论写进 `06` 的新小节（`§116` 起），带地址与行号
3. **实现**：只改 `app/forgebridge/cad_cells.py`（或新模块），开关默认关，先用 env 验证
4. **量**：`deviation.py 9 12.0`（含按面积那行）+ `outline.py 9 12.0` +
   `moi_per_face.py`（逐面计数）+ `def_tris.py 6,7,8,9,11`（不许把别的件弄坏）
5. **判定**：`tests/t03_routes.py`、`run_all.py t16…t22`、`ref_origin.py`、`phase_order.py`
6. **提交**：一条 commit，标题写清「多少 → 多少」，正文写代价；`11` 的基线与队列同轮改
7. 没量出数字的结论不写；量出来变差的，写「为什么还是值得」或直接回滚

## 5 红线

- **不动用户参数**：12° 是用户给的，不改角度去凑面数（§113 已论证过这么做不对）
- **不让 §115 的七条门限倒退**：面数 ≤1.25×MoI、面积 ≤0.5%、面积加权 p50/p90/p99 ≤0.5×MoI、
  max ≤0.3×MoI、轮廓 worst ≤20 mm。任何一轮之后必须仍全 PASS
- **不碰个人目录**：Desktop 上只读那个 STEP，不整理、不移动、不删
- **别重载 269 MB STEP**：用 `tests/runs/hull4/out/*.cad/<def>.xbf`
- **每次 commit 都要能被下一轮独立复现**：命令、env、数字三样齐全

## 6 三天排期（每轮主题，允许按证据改道）

| 轮 | 主题 | 交付 |
|---|---|---|
| 1 ✅ | **两种跨面解释各测一条**：法向夹角否掉「域合并」，`IwGrid` 否掉「paving」 | `06 §116`（夹角表 + 剩下的矛盾） |
| 2 ✅ | **排除探查器错**：`outline.py` 改按精确投影绑定 MoI 顶点，重数 70/72/80/100 | **非 0**：四条边各 30 个顶点、0.0000 mm → §114.3 整段作废（`06 §117`） |
| 3 ✅ | **边界列数（量）**：295 条差按边/面拆开；`IwLine::Tessellate` 证明段数由调用方给 | `06 §118`，`edge_cols.py` / `edge_cells.py` |
| 4 ✅ | **规则读出来了（`06 §119`）**：`IwCurveTessDriver::TessellateCurve` 给 `n = L/step + 1` 个等距内点、端点半格；`TestStep` 有 13% 滞回；`Initialize` 三容差取小 | `D:\工具\rea-moi\curve-driver\`（4 段伪代码 + README） |
| 5–7 ✅ | **step 从哪来**：`MaxEdgeLength` 是导出的第五个容差（`IwMeshContainer+0x198` → 驱动 `+0x30`），本次 step ∈ (121.2, 131.3]；`FB_EDGE_STEP=125` 下边界弦 868→922、面数 1,778→1,855 | `06 §120`，开关默认关 |
| 6 ✅ | **边界采样的第二容差**：`L/1000` 相对弦高（`0x180541100:111` → `0x18013a2fc:119`），实测 74 条边比值中位 1.06；我们 41 条欠 / 14 条过；`FB_REL_SAG` 默认关（3.0 档 max 13.33→10.78，面数 +126）。顺带证伪两件：MoI 导出不焊（803 对顶点 <5 mm）、V0 逐面计数与门限 6 冲突 | `06 §121` |
| 7 ✅ | **板面内部按同一法则放粗** —— **前提已被实测否掉**：板面 u 行按网格真实节点读 15.43（23/27）/11.58（26/28），对 `L/1000` 的 9.39/9.27 **已超 1.25–1.65 倍**，没有格子可还；放到 MoI 的 15/13 列要 **33.2 mm**（越门限 6 的 19.2 与门限 7 的 20 各 1.7 倍）。22 列本身来自 `_axis_count` 的 11 + §100 的 2× 封顶。`FB_GRID_SAG` 已落、默认关（3.0 档 1,730 面，门限一位不动，但边界弦 864→816） | `06 §122`、`D:/工具/rea-moi/grid-quadtree/` |
| 8–10 ✅ | **切分树的三个容差**：写入点在构造驱动的栈帧（`0x180335748:355–368`）——`+0x30` = `MaxEdgeLength`（125 mm）、`+0x38` = 最小边长（0）、`+0x48` = 长宽比（0）。125 mm 盖要 ≥3,924 叶子 / ≥7,848 三角面，而导出只有 481 个 n-gon / 1,530 面 ⇒ **15 个 n-gon 不是叶子**~~，两个原问题都答反了：15 是合并层的输出~~（**这两句已被 §124 推翻：15 就是叶格数，没有合并层**；**§125 再进一层：125 mm 在面内根本不生效，`≥3,924 叶` 这条预测整体作废**），搬树不是撑大 max 而是撑大面积（门限 1 的 4.1 倍），这条路直接死 | `06 §123`，容差表 + `leaf_cap.py` |
| 8–10' ✅ | **合并层**：**不存在**。`Phase2CreateFacePolygons`（`0x18053d940:26`）→ 缓存虚表 `+0x60` = `BuildTree`（`0x18051d820`）→ `AddQuadBoundaries` 按叶子逐个 `CreateRectangle`（`0x18051a920:503`），`OutputFacePolygons` 无合并调用。面 23/27 = **15 格**、26/28 = **13 格**，v 只有 2 层；u 步长 0.0233×3 / 0.0455×2 / 0.0904×10（= §98.1 那张表 = §120.6 的 866 mm 节点）⇒ §123.3 的 770 叶不描述导出，125 mm 在这棵树上没生效；V0 在板面上与门限 6 互斥 | `06 §124`，`ngon_lattice.py` |
| 9' ✅ | **尺寸判据为什么不咬**：125 mm 的盖**不是面内判据**。`SubdivideNode`（`0x18049c508`）无判据（纯中点 k-d、节点吸附 `extent/10000`）；判定在 `SubdivideToTolerances`（`0x18049d140:37`）→ `0x1805421c0` → `0x180541890`；驱动是同一个（`IwTess+0x78` → `cache+0x610`），`bVar11` 不短路。125 只活在 `FindTessellationSplits`（`0x18046f11c:120`）的「弦高=0 且角度=0」守卫里，真实导出走 `TessellateByPureBisection`。实测 481 个 n-gon 中 **421 个**边 >125（中位 351、最大 1,575），平面面 20 是 **1 个** 64 边 n-gon（1,823 mm）⇒ §123.2/§123.3 作废 | `06 §125`，`max_edge_live.py` |
| 10' ✅ | **没有「一级切多宽」**：`SubdivideNode` 只有 `(lo+hi)*0.5` 一个切分点 ⇒ 宽度必为 `根宽/2^m`，「2 倍一档」是二分台阶、且**不做 2:1 平衡**（相邻差 4 倍很常见）。`FUN_1801aabe8` 四个判据（弦长/弦高/角度/**速度比 ∈[0.5,2]**）+ 三处半分阈值；`code==2` 不触发切分。实测面 23/27：14 个内点在 43.87 格整数格上（残差 ≤2.2 mm），格宽 1:2.00:4.00，15 = 4+2+9；粗格 0.0912 非全跨 2 幂分之一 ⇒ 树根不是整张面 | `06 §126`、`curve-driver/` 追加 3 份伪代码 |
| 11' ✅ | **判树根**：不是边界节点（板面是通高条带，边界继承格线）、不是样条节点（14 个里只 2 个对上，其余差 16–267 mm）、**也不是任何容差**（粗档 853 mm 的弦高 0.4–21.8 mm、转角 0.2–8.6°、速度比 1.000，尖端 213 mm 的 2–4 mm / 4–5°，四条判据谁都不该切它）。档内等弧长（±0.5%）、档间 1:2.00:4.00 ⇒ 基网格 = **11 个等弧长列**（853.0×11 = 9,383 mm 中线全长），尖端在基列内加密 4×/2× | `06 §127`，`root_grid.py` / `cell_criteria.py` |
| 12' | **11 从哪来**：读 `IwSurface::FindTessellationSplits`（`0x18046f11c`）全函数（§125 只读了 `:120` 守卫与 `:196` 等分）；它不产生 11 就去读 `BuildTreeWithSubdivision`（`0x18051db50`）的根构造 | `06 §128` |
| 11–13 | `TriangulateFace` vs `TriangulateFaceFastest` vs `TriangulatePlanar`：耳切顺序（V3 的前提） | `06 §119` |
| 14–18 | 按规格实现，先单面（23/26/27/28），再全件；开关默认关，V0/V1/V2 逐级验 | 默认值是否切换 |
| 19–21 | 全件回归 + 其余 def（6/7/8/11）+ §115 七条门限复核 | 判定全过 |
| 22–24 | 三天总结：V 级评定、未解项、下一步建议 | `06 §120` |

节奏由自动化驱动：**每小时一轮**，从 2026-12-03 17:30 到 2026-12-06 17:30 共 72 轮，跑满自动停。
表里的「轮 1–24」是按主题划的阶段序号，不是固定轮数：一个阶段可能吃掉多轮，也可能一轮跨两个阶段；
以「一轮只做一件事、当轮必须有数字」为准，别为了对齐编号跳过取证或跳过量。

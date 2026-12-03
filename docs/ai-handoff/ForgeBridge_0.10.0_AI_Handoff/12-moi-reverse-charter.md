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

## 3 已知：MoI 的细分是两段，我们只仿了第二段

`decomp_note.md` 已经把第一段的骨架写清（`IwPolyFace::TessellateWithQuads`）：
面栈 + 后进先出、边按 `(平均边长 × 30/tol + 进出角)` 打分、选分最低的边切、切到边数 < 5
再 `TriangulatePlanar`。**这一段我们完全没有**——我们的 `_grid_mesh` 是张量网格，
`_coarsen`/`_redistribute` 是在张量网格上做让步。

MoI 的管线按证据推断是：

```
IwSurface → IwTess（按 tol 出等参网格） → IwGrid（跨面的格子网络，paving）
          → IwPolyFace::TessellateWithQuads（多边形化 + 打分切分）→ TriangulatePlanar
```

`IwGrid` 就是 §114.3 里「一条 9.5 m 板边上一个顶点都没有」的来源：格子是**跨面**铺的，
不是每张面各铺各的。这一层是三天的主攻方向。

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
| 1–4 | `IwGrid` 的跨面 paving：格子从哪来、怎么跨过 CAD 边、种子尺寸由谁定 | `06 §116`，`parity.py` 骨架 |
| 5–8 | `IwTess` 的等参网格与 `tol` 的关系：它的 12° 到底作用在哪一层 | `06 §117`，逐面 V0 对照表 |
| 9–12 | `TessellateWithQuads` 的打分与切分：把 §decomp_note 的骨架补成可执行规格 | `06 §118`，切分原型 |
| 13–16 | 用新规格重铺 23/26/27/28，比 V0/V1/V2 | 若 V2 达标就切默认，否则留开关 |
| 17–21 | 全件回归 + 其余 def（6/7/8/11）+ 门限复核 | `06 §119`，`11` 收官 |
| 22–24 | 三天总结：V 级评定、未解项、下一步建议 | `06 §120` |

一天 8 轮、每 3 小时一轮的节奏由自动化驱动：`11` 的 §5 之外单独一条，跑三天自动停。

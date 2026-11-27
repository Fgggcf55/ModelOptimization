# 02　工作记录与局部处理

## 一份几何，多次装配

`cad_source.read_step` 用 `STEPCAFControl_Reader` 读入名称、颜色、装配和 B-rep，工作单位设为毫米。`XCAFPrs_DocumentExplorer` 遍历实例树。每个树节点得到当前项目内的整数 `id`；叶节点另有 `definition`，指向实际几何。两个名称相同的螺钉可以是不同实例，同一份定义也可以在装配的不同位置被引用。规则按实例 `id` 保存，几何按 `definition` 共享。重新导入生成新项目时，应重新解析节点，不能将旧项目里的整数 ID 直接套用。源码见 `cad_source.py:22 · read_step`、`cad_source.py:124 · describe_assembly`。

每份定义写成一个 `<definition>.xbf`，保存独立的 XCAF 文档、其 CAD 形体与面级外观。节点保存相对于父节点的 3 × 4 变换，遍历顺序为先父后子；平移单位为毫米，行优先。定义与实例颜色有差异时，节点另存 `color`。本版读取后保留可单独加载的原始部件定义。显示完整装配和最终导出整机都需要遍历全树。

## 状态与磁盘文件

| 时刻 | 持久状态或草稿 | 主要磁盘动作 |
|---|---|---|
| 仅打开 | `draft=true`、`revision=0`、空 `rules` 和 `variants` | 草稿内 `scene.forgebridge.json` 加 `parts/identity`、多个 XBF。首开不生成 GLB |
| 第一次应用 | 持久记录 `<基础名>.forgebridge.json`，`draft=false` | 将原始 CAD 目录迁移为工作目录，读取选中的冷缓存定义，保存所选网格和规则。仅应用设置时，`<基础名>` 自身不一定是已经存在的 GLB 文件 |
| 后续应用或恢复 | `revision` 每次成功的 apply 加 1 | 修改所选实例的 `rules` 和 `variants`。恢复操作移除对应两个条目；其他实例继续保留 |
| 重新打开记录 | 依据 schema、项目 UUID 与 `identity` 找到工作目录 | 可由缓存还原 CAD 与已处理几何。工作目录完整时，原 STEP 可以离线 |
| 保存基础模型／导出整套 | 生成实体输出文件和 `.report.json` | 基础模型使用原始基础网格；整套导出使用已应用规则，给其他有 CAD 面的节点补齐网格。普通 export 本身不增加规则修订号 |
| 关闭窗口 | 该窗口的未保存草稿及短期显示目录被清理 | 已提交的工作记录与其 CAD 部件目录可继续使用 |

Windows 默认缓存根为 `%LOCALAPPDATA%\ForgeBridge\CAD`，`FORGEBRIDGE_CAD_HOME` 可以指定其他根。同盘首次保存通常把目录改名为工作记录旁的 `<基础名>.cad`。跨盘时，为避免首次局部处理复制整机，真实缓存留在应用数据根的 `projects/<项目 UUID>`，记录置 `store_external=true`。移动到另一台电脑时，把真实目录完整复制到记录旁，并按记录的 `store` 字段命名，保留其中的 `identity`。保存后，界面文件提示可查看实际目录。源码见 `cad_workspace.py:24 · home`、`cad_workspace.py:43 · store_for`、`cad_workspace.py:177 · _persist`、`gui.py:842 · Window.closeEvent`。

应用 1.00 会为该实例保留一份基础网格状态，可以继续选布线。点击「恢复原样」会移除该实例的规则和变体引用，使其回到原始 CAD 显示。

## 记录、请求与结果的三个层次

`forgebridge.cad.v2` 的记录主要包含 `id`、`revision`、`tree`、`up`、`rules`、`variants`、`store`、`draft`、`preferred_format`、`blender_compatible` 和源文件信息。树中保存 `id/parent/name/local/definition/cad_faces/reference_span`。下面是左把手的实际规则和部分结果字段，截取用于说明字段含义。

```json
{
  "rules": {"2": {"ratio": 0.1, "mode": "ngons"}},
  "variants": {"2": {
    "node": 0, "source_triangles": 4076, "triangles": 308,
    "source_vertices": 2438, "vertices": 182
  }}
}
```

实际 `variants["2"]` 还含几何缓存 `key`、`surface_parameters` 与 `cad_fallback`。这里 `"2"` 是整机实例 ID，`definition=1` 是独立 CAD 定义，`node=0` 是该部件局部 GLB 里的节点号。三者用途不同。`surface_parameters.angle_deg` 记录 CAD 路线实际使用的角度，包括自动预算调整后的结果；请求字段 `rough_deg` 在结果中叫 `rough_angle_deg`。工作进程的 `done.result` 还带 `project`、`store`、派生树行和统计。磁盘报告的数据结构与 `done.result` 有区别。源码见 `cad_workspace.py:77 · _rows`、`cad_workspace.py:88 · describe`、`cad_workspace.py:207 · _export`。

## 为什么第二组不用重新读取整机

1. `process(action='apply')` 读取记录和树元数据，校验修订号，把 `edits` 的键映射为叶节点。随后只对这些实例调用 `part_variant`。树刷新可以遍历元数据。
2. 基础几何键对 `[程序版本, 定义编号, 实例覆盖色]` 求 SHA-256。每个项目有自己带 UUID 的目录；相同定义的相同颜色可以复用一份基础 GLB。变更有效实例颜色会产生另一个基础键。
3. `ratio=1` 时使用基础键；减面几何键另含 `[基础键, ratio, (angle_deg, small_mm, rough_deg), reference_span]`。已有网格和 `.result.json` 时跳过几何计算。基础缓存缺失时才从 XBF 读形体并离散；基础缓存命中时，换角度仍可能从已编码的 CAD 曲面重新采样。
4. 面型模式独立校验。非三角模式会按 `<几何键>.<mode>.checked` 记录校验结果，所以只换布线可复用减面几何；第一次使用该布局仍要计算或验证布线。预览与 FBX 写出根据面型构建需要的边和多边形。
5. 首次发布与后续更新都会检查修订号。记录按临时文件替换，发布整组输出时若遇到重名会回滚这次创建的成员。并发编辑后收到修订冲突，应先重新打开记录，再基于新修订提交。源码见 `cad_workspace.py:125 · part_variant`、`cad_workspace.py:278 · process`、`staged.py:128 · _check_revision`、`staged.py:70 · _publish_bundle`。

## 怎样读局部处理日志

| 字段 | 正确的统计单位 |
|---|---|
| `scope.selected` | 此次申请处理的装配实例 ID |
| `scope.cad_definitions_read` | 本次为构建基础网格从 XBF 读取的定义编号序列。两个覆色不同的实例可能出现同一编号两次 |
| `scope.computed` | 新计算的几何结果数；已有基础 GLB 时，仍可能需要生成新的减面结果 |
| `scope.reused` | 命中的已有结果数，包括同批次前一个实例刚写入的缓存 |
| `result.triangles`、`result.vertices` | v2 按已转换实例加总。整套导出时全装配计数请读 `file_counts` 或 `export_totals` |
| `file_counts.side_histogram` | 面边数到数量的映射，统计口径见 [布线与导出](05-topology-export.md) |

若看到 `cad_definitions_read=[]` 且 `computed=1`，本次仍做了计算，只是复用了现有基础几何。v1 使用 `staged._working` 和整机基础网格；要改局部读取性能，先检查记录首行附近的 `schema`。源码见 `staged.py:324 · process_record`、`staged.py:184 · _working`。

## 一个模型只留一份记录

`staged.available_output` 永远往后加 `_1`、`_2`…，所以每导入一次同一个 STEP 就会多出一整套 `<模型>.glb`、`<模型>.glb.forgebridge.json` 和 `<模型>.glb.cad`。

导入时先找**同一个源文件**的成品记录（`staged.py · existing_project`）。命中条件是全部满足：文件名是 `<stem><ext>.forgebridge.json` 或 `<stem>_N<ext>.forgebridge.json`；记录 `schema == forgebridge.cad.v2`；`source_path` 与所选 STEP 同一路径；记录里的 `source_size`（`cad_workspace.load` 写入）与当前文件大小一致；`<store>/identity` 里的 UUID 与记录 `id` 相同。命中就安静地走 `open_record`，一个字节都不重写，状态栏说明"已继续上次的工作记录：…"。

* 源文件被改过（大小变了）→ 当作新模型重新导入，`_N` 这次是**合法的版本**，不会拿旧缓存冒充新几何。
* 记录损坏/缓存目录被删 → 退回正常导入（`gui.finished` 里的回退分支），不会卡住队列。
* 同名的另一个文件（路径不同）不会被误认：`source_path` 必须完全一致。

[下一篇　从 CAD 曲面到网格](03-cad-meshing.md)

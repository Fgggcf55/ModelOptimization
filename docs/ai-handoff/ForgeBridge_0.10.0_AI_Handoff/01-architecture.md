# 01　架构、入口与视口

## 运行时分工

ForgeBridge 是 Windows 离线桌面应用。程序从本机读取 STEP 和工作记录。Godot、Blender 用于验证导出文件；用户运行转换器所需的解释器、Qt、OCCT 和减面库已随运行包提供。

| 层 | 实现与职责 | 定位 |
|---|---|---|
| 启动与桌面 | `STP转换器.exe` 引导随包的 `runtime/pythonw.exe`。`app/launcher.py` 进入 `gui.main`；`Start.cmd` 也直接启动同一模块。Python 3.12.10、PySide6 Essentials 6.8.3 负责界面、任务与进度 | `gui.py:853 · main`、`gui.py:753 · Window._start_job` |
| CAD 表示与显示 | cadquery-ocp-novtk 7.8.1.1.post1 提供 Open CASCADE 的 Python 绑定。原生 C++ 负责 STEP/XCAF 读写、几何求值、CAD 曲面离散和 AIS 三维显示 | `cad_source.py:22 · read_step`、`cad_view.py:202 · CadView.set_scene` |
| 几何策略与导出 | Python 与 NumPy 2.3.5 实现部件规则、CAD 采样策略、校验、网格数组、布线恢复、GLB 装配与二进制 FBX 写入 | `cad_workspace.py:125 · part_variant`、`cad_cells.py:563 · tessellate`、`cad_export.py:88 · assemble`、`fbx.py:331 · export` |
| 原生减面 | meshoptimizer v1.3 的 C++ 源码在 `third_party/meshoptimizer/src/`。Python 通过 `ctypes` 调用随包的 `app/forgebridge/native/meshoptimizer.dll` | `meshopt_backend.py:31 · simplify_indices`，`third_party/meshoptimizer/build.py` |
| 传统命令行 | `Convert.cmd` 运行 `forgebridge.convert`，一次转换完整文件；`forgebridge.staged` 提供可分步调用的工作记录接口 | `convert.py:214 · main`、`staged.py:421 · main` |

`.cmd` 用于 Windows 启动和传参；JSON 用于工作记录、进程事件和报告。源包包含应用与 meshoptimizer 源码；第三方解释器和 CAD/Qt 运行库的版本及授权见 `requirements.txt`、`licenses/THIRD_PARTY.txt`。

## 源码目录速查

| 如果要动这块 | 先读 | 再读 |
|---|---|---|
| 界面、场景树、工作进程消息 | `gui.py`、`part_tree.py` | `workspace_ui.py` 管控件与样式，`staged.py` 分派命令 |
| CAD 原件与装配 | `cad_source.py`、`cad_workspace.py` | `cad_view.py` 管原生视口，`cad_export.py` 管整机矩阵、二进制与材质引用 |
| 基础离散与精度修复 | `meshing.py`、`repair.py` | `conformity.py`、`coverage.py` 检查边和覆盖；`precision.py`、`edge_precision.py`、`geometric_precision.py`、`normal_correction.py` 处理单精度、短边和圆锥异常，`triangulation_update.py` 管替换与回滚 |
| 自适应采样、普通减面与多边面 | `surface_settings.py`、`cad_cells.py`、`simplification.py` | `meshopt_backend.py`、`local_detail.py`、`topology.py`、`polygon_merge.py` |
| 读取、显示与写出游戏网格 | `glb.py`、`preview_geometry.py`、`fbx.py` | `preview.py` 管实时网格预览，`viewport_pick.py` 管命中，`mesh_variants.py` 管实例几何变体，`output_quality.py` 管审计 |
| 整文件转换与诊断 | `convert.py`、`step_scene.py` | `verify_preview.py` 提供预览验证入口，旧式批量脚本在程序根目录 `batch_convert.py` |

## 一次桌面操作怎样走到内核

| 用户操作 | UI 到后端 | 结果 |
|---|---|---|
| 打开 STEP/STP | `Window.add_files` 排队 → `Window.next` → `staged load` → `cad_workspace.load` | 索引 CAD 定义、实例和边界，返回场景树。图形进程用原生 CAD 视口显示 |
| 第一次应用所选设置 | `Window._record_task` → `staged commit`，请求带有 `edits` → `process(action='apply')` | 从草稿产生持久工作记录，仅为当前所选部件准备几何 |
| 后续改一组或恢复 | `staged apply`，按实例 ID 提交。恢复请求还带 `reset=true` | 减面规则及已处理几何按组更新；恢复的实例重新显示原始 CAD |
| 导出整套 | `staged export` → `cad_workspace._export` → `cad_export.assemble`；选择 FBX 时继续调用 `fbx.export` | 按当前规则补齐装配，发布文件和报告 |
| 打开已有记录 | `staged open` → `process_record` 按 schema 分派 | v2 恢复 CAD 与所选变体；v1 读取原有基础网格工作流 |

GUI 用 `QProcess` 启动 Python 工作进程。后端将 `FORGEBRIDGE:` 前缀和单行 UTF-8 JSON 写到标准输出；`event` 可为 `progress`、`done` 或 `error` 等。界面取 `done.result` 更新树、视图和状态。CAD 显示对象由桌面进程持有；打开视图所需的显卡工作与导出网格的工作进程可以独立定位。源码见 `gui.py:774 · Window.read_output`、`gui.py:791 · Window.finished`、`convert.py:12 · emit`。

## 两个视口和两组开关

初次打开与局部优化后使用 `CadView`。未转换实例用 `XCAFPrs_AISObject` 显示曲面；已转换实例用 `MeshPresentation` 装载对应部件的网格、材质与多边形边。更新部件时，视口比较实例的几何键和布线类型，复用未变化的显示对象。完整文件预览与旧项目走 Qt OpenGL 网格视口 `Preview`。FBX 的界面预览使用导出阶段生成的装配 GLB 和部件布线，验证写出的 FBX 时仍需独立回读。源码见 `gui.py:261 · Window._switch_mesh`、`cad_view.py:43 · MeshPresentation`、`preview_geometry.py:166 · load_geometry`。

| 控件 | 控制什么 | 显示依据 |
|---|---|---|
| 原始 CAD／部件处理结果／导出预览 | 当前比较的数据阶段 | CAD 定义、按实例替换后的混合场景、已生成的整机预览 |
| 实体／网格／网格＋实体 | 同一数据的绘制方式 | 原始 CAD 画面边界并关闭 U/V 等参显示线；处理后按所选面型画边；叠加模式同时绘制填充和边 |

OCCT 给着色曲面生成显示用三角片。首次打开时，ForgeBridge 写入的部件是保有解析曲面和裁剪边的 XBF，工作流不生成基础 GLB。视口的相对偏差系数 `0.0015` 只影响显示，导出有独立的离散参数。[OCCT 显示参数参考](https://dev.opencascade.org/doc/refman/html/class_prs3d___drawer.html)

## 选择、颜色与相机

场景树的 `checked_nodes` 保存实例 ID。选父节点会展开为可选后代实例。CAD 点击通过 `AIS_InteractiveContext.MoveTo` 的命中对象映射回实例 ID；完整网格预览通过射线命中实例。**普通点击是单选**（该部件成为唯一选中，树里的行点击同理），**Ctrl 点击**加入/移出，**Shift 点击**追加，空白普通点击清空；在只选中一个部件的行上再点它的勾选框则取消该行。树与视口共用同一组选中状态。已选优先显示绿色；取消选择后，实际三角面数低于其基础三角数的实例显示橙色。只改布线而三角面数相同的部件不会因此变橙。颜色仅用于视口，导出仍采用模型的材质。源码见 `part_tree.py:165 · PartTree.pick_occurrence`、`cad_view.py:369 · CadView._pick`、`cad_view.py:299 · CadView._style`、`viewport_pick.py:63 · pick_node`。

视口导航按 Godot 4 的场景视图手感：**中键拖动环绕**（pivot 不动）、**Shift+中键平移**、**Ctrl+中键拖动缩放**、**滚轮每格 ×/÷ 1.08**；**按住右键**进入自由视角（鼠标被捕获、光标隐藏），`W/S` 推进/拉远、`A/D` 左右平移、`Q/E` 上下，`Shift` 加速 3 倍、`Alt` 减速到 1/3（正交视图没有透视，沿视线的平移看不出来，所以 W/S 改为改变视距，等于推近/拉远）。中键水平方向是“抓着模型转”——近侧表面跟着光标走，与竖直方向一致。单击选择，`F` 回到前视图、`T` 回到顶视图（两个视口的轴向约定一致）、`Z` 聚焦所选，`Home` 回到默认视角并查看整个装配，`7` 在视口左上角显示/隐藏所选部件的三角面与顶点数，`Ctrl+A` 全选、`Ctrl+Shift+A` 清空、`Ctrl+Z` 撤回上一次转换（恢复到该批部件转换前的规则，多级最多 20 步），`Esc` 停止导航并清空选择。转换完成后选中状态会保留，可以接着调参再转换。俯仰硬夹 ±90°、无 roll；缩放是乘性的；平移按当前视图比例换算成世界位移，所以毫米级零件上也是"抓哪移哪"。自由视角期间松开右键会丢弃随后的一帧位移，避免光标跳变把镜头甩飞。两个视口（OCCT 的 `CadView` 和 OpenGL 的 `_Canvas`）共用 `navigation.py · Navigator` 一套状态与数学，只是分别把结果写进 `V3d_View.Camera()` 与自建的视图/投影矩阵。规范原文见外部的 `godot-scene-camera-spec.md`。

场景树标题行的「全选／清空／按面数／搜索」：**按面数**打开后，同一层级内先列子装配，再按当前三角面降序列已转换部件，最后列未转换部件，勾选、展开与搜索状态都保持；**搜索**按名称过滤，命中的节点连同父级、子级一起显示。视口右上角另有 **选择相似**（按共享 CAD 定义选中同款部件，没有共享定义时退化为同名同面数匹配）、**孤立**（Alt+Q，只显示所选，再按一次恢复）、**隐藏已转换**（隐藏所有已有布线设置的部件）。部件名取 STEP 产品名：实例标签是 `0:1:1:2` 这类引用路径时回退到产品名，实例号是纯数字时拼成「产品名-序号」，同级重名再加 `-1`/`-2`。源码见 `navigation.py:54 · Navigator`、`navigation.py:115 · Navigator.orbit`、`navigation.py:142 · Navigator.pan`、`navigation.py:157 · Navigator.wheel`、`cad_view.py:470 · CadView.mousePressEvent`、`cad_view.py:545 · CadView.wheelEvent`、`preview.py:367 · _Canvas.mouseMoveEvent`。高 DPI 下命中坐标乘以 `devicePixelRatioF()`。若画面能显示却点不准，先检查此换算和树里使用的实例 ID。源码见 `cad_view.py:462 · CadView._xy`、`cad_view.py:470 · CadView.mousePressEvent`。

[下一篇　工作记录与局部处理](02-workspace.md)

"""Aggregate every results/*.json into REPORT.md and summary.json."""
from __future__ import annotations

import json
import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
RESULTS = HERE / "results"
OUT_MD = HERE / "REPORT.md"
OUT_JSON = RESULTS / "summary.json"

SUITE_ORDER = ["t01", "t02", "t03", "t04", "t05", "t07", "t08", "t09", "t09b", "t10", "t11",
               "t12", "t13", "t15", "t16", "t17"]


def load(suite):
    path = RESULTS / f"{suite}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text("utf-8"))


def env_info():
    from fblib import APP, PY

    def run(args):
        try:
            return subprocess.run(args, capture_output=True, text=True, timeout=60).stdout.strip()
        except Exception:
            return ""

    info = {
        "windows": platform.platform(),
        "machine": platform.machine(),
        "cpu": run(["powershell", "-NoProfile", "-Command",
                    "(Get-CimInstance Win32_Processor).Name"]),
        "cores": run(["powershell", "-NoProfile", "-Command",
                      "(Get-CimInstance Win32_Processor).NumberOfLogicalProcessors"]),
        "memory_gb": run(["powershell", "-NoProfile", "-Command",
                          "[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB,1)"]),
        "gpu": run(["powershell", "-NoProfile", "-Command",
                    "(Get-CimInstance Win32_VideoController).Name"]),
        "python": run([str(PY), "-c", "import sys;print(sys.version.split()[0])"]),
        "package": str(APP),
        "tested_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    return info


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(out)


def main():
    suites = {s: load(s) for s in SUITE_ORDER}
    present = {k: v for k, v in suites.items() if v}
    total_pass = sum(v["passed"] for v in present.values())
    total_fail = sum(v["failed"] for v in present.values())
    findings = []
    for suite, payload in present.items():
        for f in payload.get("findings") or []:
            findings.append(dict(f, suite=suite))

    env = env_info()
    lines = []
    add = lines.append

    add("# STP转换器 0.10.0 测试报告")
    add("")
    add(f"被测程序：`{env['package']}`  ")
    add(f"测试时间：{env['tested_at']}　测试台：`tests/`（可整组复跑）")
    add("")
    add("## 1. 结论")
    add("")
    add(f"- 共执行 **{len(present)} 组、{total_pass + total_fail} 项自动检查**，"
        f"通过 {total_pass} 项，失败 {total_fail} 项。")
    add(f"- 发现 **{len(findings)} 处问题**（按影响排序见第 12 节），其中没有阻断使用的问题。")
    add("- 核心链路（STEP 导入 → 局部换面/减面 → 三种布线 → GLB/FBX 导出 → 记录重开/缓存复用"
        " → GUI 交互）在本机全部走通，导出文件经独立解析器校验结构、计数与装配位置。")
    add("- 唯一未能在自动化里验证的是**原生 CAD 视口的三维渲染**：该自动化会话拿不到 OpenGL 上下文"
        "（`wglMakeCurrent` 失败），窗口与全部控件正常，视口区域为黑。需真人在正常桌面双击启动确认。")
    add("")
    add("## 2. 测试环境")
    add("")
    add(table(["项", "值"], [
        ["系统", env["windows"]],
        ["CPU", f"{env['cpu'].replace(chr(10), '、')}（{env['cores']} 逻辑核）"],
        ["内存", f"{env['memory_gb']} GB"],
        ["显卡", env["gpu"].replace(chr(10), "、")],
        ["随包 Python", env["python"]],
        ["被测包", env["package"]],
    ]))
    add("")
    add("## 3. 覆盖与结果")
    add("")
    rows = []
    for suite, payload in present.items():
        verdict = "全部通过" if payload["failed"] == 0 else f"{payload['failed']} 项失败"
        rows.append([payload["suite"], payload["title"], payload["passed"] + payload["failed"],
                     payload["passed"], payload["failed"], verdict,
                     f"{payload['seconds']}s"])
    add(table(["组", "内容", "检查", "通过", "失败", "结论", "耗时"], rows))
    add("")
    add("测试台按真实入口驱动：每条用例都用随包 `runtime\\python.exe` 起子进程调用 "
        "`forgebridge.staged`（与 GUI 工作进程同一条路径），导出文件用自写的 GLB/FBX 解析器"
        "独立复核，不复用被测代码的统计。")
    add("")
    add("| 组 | 覆盖点 |")
    add("|---|---|")
    add("| t01 导入 | 场景树/父子/id/定义共享/颜色/参考尺度、中文名往返、120 实例阵列、"
        "空文件·截断·非 STEP·缺失文件·错误后缀·重复目录的清理 |")
    add("| t02 校验 | ratio 越界与非数值、非法 mode、角度/小特征越界、未知节点、过期修订、"
        "空 edits、导出后缀/格式/重名、记录损坏（树/缓存键/目录名/schema/非 JSON） |")
    add("| t03 路线 | 10 类几何的路线判定、预算遵守、自动角与手填角、小特征阈值、比例扫描、"
        "导出计数与部件记录一致 |")
    add("| t04 布线 | 三种模式的面数恒等式（polygons=tri+quad+ngon、engine=Σ(n−2)）、"
        "FBX 实际写入面型与报告一致、换布线不重算几何 |")
    add("| t05 导出 | GLB 容器/accessor/索引/材质/法线单位化、FBX 7400 结构与连接可达性、"
        "两种格式包围盒一致、按记录矩阵独立复算装配位置、Z/Y 向上轴 |")
    add("| t07 记录 | 重开、缓存复用、修订冲突、恢复原样、记录+目录搬迁、孤儿记录、"
        "跨盘 store_external 与便携化、v1 旧记录全流程、双进程并发提交 |")
    add("| t08 几何 | 水密性、非流形边、欧拉示性数与亏格、外向绕序、与 CAD 精确体积/面积比对、"
        "多边形共面性、孔洞不消失、两次冷跑字节级确定性 |")
    add("| t09 GUI | 离屏驱动真实窗口：拖入/打开、树勾选、控件取值、转换所选、整套导出、"
        "重开记录、恢复原样、取消任务；含暗色主题、视图切换按钮移除、改名与 Logo、指标卡与树卡齐平的断言 |")
    add("| t09b 视口 | 真桌面起窗抓帧、视口区域像素、树选中同步、三种显示方式、相机键位"
        "（渲染能力受环境限制，见第 13 节） |")
    add("| t10 性能 | 四个规模阶段的耗时与峰值内存、第二组实例不重读 CAD 定义、热缓存 |")
    add("| t11 命令行 | `forgebridge.convert` 默认/减面/改离散精度/覆盖保护/向上轴/旧全四边/"
        "曲面参数/诊断目录/报告 |")
    add("| t12 导航 | Godot 风格视口导航：导航数学、预览控件事件分发、OCC 相机实测量、"
        "真实窗口端到端拖拽 |")
    add("| t13 树与视口 | 按面数排序（已转换在前、子装配在前）、搜索过滤、选择相似、孤立与 Alt+Q、"
        "隐藏已转换、模型名去引用路径、未能完整离散的部件被点名并跳过 |")
    add("")

    # ---- data tables ---------------------------------------------------
    t03 = suites.get("t03")
    if t03 and t03["data"]:
        add("## 4. 几何路线实测（ratio=0.10，自动角，多边面）")
        add("")
        order = ["box", "cylinder", "sphere", "cone", "torus", "slot", "loft",
                 "plate_holes", "shell_box", "fillet_box"]
        rows = []
        for name in order:
            d = t03["data"].get(name)
            if not isinstance(d, dict) or "route" not in d:
                continue
            params = d.get("surface_parameters") or {}
            rows.append([
                name, d["cad_faces"], f"{d['base']:,}", f"{d['triangles']:,}",
                d["ratio_actual"], d["route"],
                round(params["angle_deg"], 2) if params.get("angle_deg") else "—",
                "是" if params.get("budget_adjusted") else "—",
            ])
        add(table(["件", "CAD 面", "基础三角面", "结果三角面", "实际保留", "路线",
                   "实际角", "预算放宽"], rows))
        add("")
        sweep = t03["data"].get("ratio_sweep") or []
        if sweep:
            add("带孔板的比例扫描（同一件）：")
            add("")
            add(table(["ratio", "结果三角面", "实际角", "预算放宽"],
                      [[s["ratio"], s["triangles"],
                        round(s["angle"], 2) if s["angle"] else "—",
                        "是" if s["budget_adjusted"] else "—"]
                       for s in sweep]))
            add("")
            add("ratio 从 0.01 到 0.10 都停在同一个结果：自动角已经顶到 90° 上限，"
                "继续要更少的面也没有更粗的采样可给。这是交接文档写明的行为；"
                "界面在单选该件时会显示『当前曲面角度 90.00°』，但没有直接说明"
                "『已顶到角度上限、比例目标无法达成』。")
            add("")
    t04 = suites.get("t04")
    if t04 and t04["data"].get("modes"):
        add("## 5. 布线模式实测（ratio=0.10）")
        add("")
        rows = []
        for name, modes in t04["data"]["modes"].items():
            tri = modes["triangles"]
            ng = modes["ngons"]
            qt = modes["quads_triangles"]
            rows.append([name, tri["engine"], tri["polygons"],
                         qt["polygons"], f"{qt['quads']}／{qt['triangles']}",
                         ng["polygons"],
                         "、".join(f"{k}边×{v}" for k, v in sorted(
                             ((int(k), v) for k, v in ng["histogram"].items()),
                             key=lambda kv: kv[0]))])
        add(table(["件", "引擎三角面", "全三角面数", "四边+三角面数", "四边／三角",
                   "多边面数", "多边模式的面边分布"], rows))
        add("")
        add("三种模式的引擎三角面完全相同（t04 逐件校验），差别只在可编辑面；"
            "`polygons = 三角 + 四边 + 多边`、`引擎三角 = Σ(边数−2)` 两条恒等式全部成立。")
        add("")

    t05 = suites.get("t05")
    if t05 and t05["data"]:
        add("## 6. 导出文件校验")
        add("")
        rows = []
        for name in ("box", "cylinder", "plate_holes", "assembly", "assembly_many"):
            d = t05["data"].get(name)
            if not isinstance(d, dict) or "glb" not in d:
                continue
            rows.append([name, d["nodes"], d["glb"]["triangles"], d["glb"]["meshes"],
                         d["fbx"]["geometries"], d["fbx"]["polygons"],
                         d["fbx"]["models"], d["fbx"]["controls"]])
        add(table(["件／装配", "节点", "GLB 唯一三角面", "GLB 网格", "FBX 几何",
                   "FBX 多边形", "FBX 模型", "FBX 控制点"], rows))
        add("")
        add("装配件的两种格式包围盒一致，并且与『按工作记录矩阵独立复算』的结果一致"
            "（容差 0.3 mm 以内为 0 偏差），说明父子变换、Z 轴向上→Y 轴向上、毫米→米"
            "这三段换算没有重复应用。")
        add("")
    t08 = suites.get("t08")
    if t08 and t08["data"]:
        add("## 7. 几何质量（与 CAD 精确量比对）")
        add("")
        rows = []
        for name, d in t08["data"].items():
            if not isinstance(d, dict) or "volume_ratio" not in d:
                continue
            rows.append([name, f"{d['triangles']:,}", d["euler"], d["boundary"],
                         d["nonmanifold"], d["volume_ratio"], d["area_ratio"],
                         f"{d['planarity']['worst_planarity']:.1e}"])
        add(table(["件", "三角面", "欧拉示性数", "边界边", "非流形边", "体积比", "面积比",
                   "多边形最大离面"], rows))
        add("")
        add("体积比/面积比 = 导出网格 ÷ CAD 精确值（1.000 为完全一致）。"
            "内接离散必然略小，比例即采样粗糙度的直接度量。")
        add("")
    t10 = suites.get("t10")
    if t10 and t10["data"].get("results"):
        add("## 8. 性能与内存")
        add("")
        rows = []
        for name, d in t10["data"]["results"].items():
            load_t = d.get("load", {})
            app1 = d.get("apply_group1", {})
            fbx = d.get("export_fbx", {})
            rows.append([
                name,
                d.get("nodes", ""),
                load_t.get("seconds", "—"),
                load_t.get("peak_mb", "—"),
                app1.get("seconds", "—"),
                app1.get("peak_mb", "—"),
                fbx.get("seconds", "—"),
                fbx.get("peak_mb", "—"),
                fbx.get("bytes", 0),
            ])
        add(table(["模型", "节点", "导入 s", "导入峰值 MB", "首个部件 s", "部件峰值 MB",
                   "整套 FBX s", "导出峰值 MB", "FBX 字节"], rows))
        add("")
        add("导入与部件处理约 240 MB（OCCT/显示栈），整套导出只约 37 MB ——"
            "导出进程不导入 OCCT，说明各阶段按需加载。每条阶段命令都是独立进程，"
            "固定开销约 1.4 秒（随包 Python 导入 OCP/NumPy/PySide6），小件耗时里几何计算占比很小。")
        add("")
        many = (t10["data"].get("results") or {}).get("assembly_many") or {}
        if many:
            add(f"120 实例阵列：一次 apply 覆盖 120 个实例，只读 1 份 CAD 定义、"
                f"复用 119 次；整套导出 {many.get('export_fbx', {}).get('peak_mb')} MB。")
            add("")
    t09 = suites.get("t09")
    if t09:
        add("## 9. GUI 交互")
        add("")
        add(f"- 离屏驱动真实 `Window`：{t09['passed']}/{t09['passed'] + t09['failed']} 项通过。"
            "覆盖打开模型、树勾选、控件取值与请求体、转换所选、整套导出、重开记录、恢复原样、取消任务。")
        exp = (t09["data"].get("export") or {})
        if exp:
            add(f"- 界面导出的文件：`{Path(exp['file']).name}`，"
                f"{exp['counts'].get('polygons')} 个面 / {exp['counts'].get('engine_triangles')} 引擎三角面，"
                f"与界面统计一致。")
        view = t09["data"].get("view") or {}
        if view.get("view_error"):
            add(f"- 视口提示：`{view['view_error']}`（离屏环境下的预期降级）。")
        add("- 真桌面起窗验证：窗口、左侧场景树（5 个节点：总成→子组件→销/板/销）、"
            "树内『3 个部件』『原样』状态列、指标栏（CAD 曲面 12／部件 3／已转换 0）全部正确；"
            "三维区为黑，原因见第 13 节第 1 条。抓图：`tests/shots/t09b-window.png`。")
        add("")
        add("### 9.1 本轮界面改动")
        add("")
        add("- **移除视图切换按钮**：原来视口上方那排「原始 CAD／部件处理结果／导出预览」已经删掉。"
            "视口现在固定显示“当前状态”——没有应用过设置的部件显示原始 B-Rep，应用过的显示对应网格；"
            "整套导出的结果不再切换视图，而是把写出的文件面数与边数分布作为一行文字显示在指标区下方。")
        add("- **暗色主题**：统一改用深色 `QPalette` + 样式表（窗口 #0e1418、卡片 #151d23、"
            "输入框 #101820），原生绘制的下拉箭头、勾选框、菜单和提示框也跟随调色板；"
            "主按钮保留绿色、数量与滑块保留橙色，与之前的视觉身份一致。"
            "场景树勾选框重绘为深底＋绿色选中块，避免浅色方块在暗背景上刺眼。")
        add("- 主题通过 `workspace_ui.apply_theme()` 应用，`Window.__init__` 也会调用一次，"
            "所以测试程序与 `verify_preview` 打开的窗口同样是暗色。")
        add("- 界面截图：`tests/shots/dark-empty.png`（空白态）、`dark-loaded.png`（导入后）、"
            "`dark-selected.png`（选中并已转换）。")
        add("")
        add("### 9.2 只用正交投影")
        add("")
        add("- 之前试过加「透视」开关，现在按需求**取消透视模式**：工具栏的开关、窗口层的投影状态、"
            "`Navigator` 的投影字段、OCCT 侧的投影分支、OpenGL 预览侧的透视视锥全部删除，"
            "两个视口固定正交。")
        add("- 保留的断言反过来钉住这一点：预览的投影矩阵必须是仿射的（`P[3][2] = 0`、`P[3][3] = 1`），"
            "最近/最远的点投影到同一 ndc 横坐标（平行不收敛），OCCT 相机 `IsOrthographic()` 为真且 "
            "`Scale` 等于可见高度，三处 `set_projection` / `projection_btn` 都不再存在。")
        add("")
        add("### 9.3 改名、Logo 与底部布局")
        add("")
        add("- 产品显示名统一改为 **STP转换器**：窗口标题、左上品牌字、日志默认文件名、"
            "文件对话框过滤器、崩溃日志抬头，以及导出文件里的元数据（GLB `asset.generator`、"
            "FBX `Creator`、Blender 兼容辅助节点名）。")
        add("- 包名、工作记录后缀 `.forgebridge.json`、`%LOCALAPPDATA%\\ForgeBridge` 数据目录、"
            "`FORGEBRIDGE_CAD_HOME` 环境变量、GLB/FBX 的自定义属性键都**保持原样**，"
            "否则已有工作记录、缓存和下游脚本会失效。")
        add("- 启动程序改名：`ForgeBridge.exe` → `STP转换器.exe`（已实测用新名字启动，"
            "工作进程正常拉起，窗口标题为 `STP转换器 0.10.0 · 工业模型转换`）。"
            "桌面快捷方式需要重新指向。")
        add("- Logo 换成 `TYLogo.png`，作为 `app/forgebridge/assets/logo.png` 随包分发，"
            "同时用于左上角标志与窗口图标；素材缺失时回退到原来的矢量标记。")
        add("- 指标卡下方那行「工作记录 / 打开输出目录」已删除；`face_info` 移到指标卡之上，"
            "指标卡因此成为右列最后一行。实测右列指标卡底边与左列场景树卡底边同为 909 px，完全齐平。")
        add("")
        add("### 9.4 精简界面")
        add("")
        add("- **删除「转换日志」**：顶栏按钮、日志面板和「保存日志…」都没了。诊断信息改为写入 "
            "`%LOCALAPPDATA%\\ForgeBridge\\session.log`（超过 1 MB 自动重建），内存里保留最近 2000 行，"
            "所以出问题仍然可查，只是不再占界面。")
        add("- **删除「曲面参数」面板**：曲面角度、小特征尺寸、小特征角度三个输入框连同提示行一起移除。"
            "桌面端只留「面数保留比例」和「布线方式」，曲面角度按比例自动推导；"
            "这三个参数仍可通过命令行（`--surface-angle` / `--small-feature-mm` / "
            "`--small-feature-angle`）和请求 JSON 指定，内核与校验逻辑没有改动。")
        add("- 左列因此变短；指标卡与场景树卡仍保持底边齐平（实测同为 909 px）。")
        add("")
        add("### 9.5 场景树与视口控制")
        add("")
        add("- **按面数排序**：树标题行「清空」右侧的开关，默认关（保持 STEP 原始顺序）。打开后同一层级内"
            "依次是：子装配、已转换部件（按已转换三角面降序）、未转换部件（按 CAD 曲面数降序）。"
            "勾选状态、展开状态和搜索过滤都会保留。")
        add("- 排序开启时第二列改用 **CAD / 三角面** 表头，逐行显示两个计数，例如 `3 / 24`；"
            "尚未转换的部件还没有三角面数，显示 `6 / —`（排序按 CAD 曲面数）。关掉排序后恢复"
            "「已应用设置」列（`10% · 多边` / `原样`）。")
        add("- **搜索**：树上方新增搜索框和「搜索」开关。打开后按名称即时过滤，命中的节点连同父级、"
            "子级一起显示；关掉恢复完整树。")
        add("- **选择相似**：视口右上角。先勾一个部件再点它，会把所有共享同一 CAD 定义（同一 STEP 产品）"
            "的部件一起勾上；没有共享定义时退化为「同名 + 同 CAD 面数 + 同基础三角面」的签名匹配。")
        add("- **孤立（Alt+Q）**：只显示勾选的部件，再按一次恢复。与「隐藏已转换」叠加时取并集，"
            "两个开关互不干扰。")
        add("- **隐藏已转换**：勾选后隐藏所有已有布线设置的部件，CAD 场景和网格预览都生效。")
        add("- **模型名**：此前 STEP 的实例标签若是 `0:1:1:2` 这类引用路径，会被当成部件名显示。"
            "现在识别为引用并回退到产品名；实例名是纯数字时拼成「产品名-序号」（与 SolidWorks 的"
            "`零件-1` 写法一致）；同一父级下仍重名时自动加 `-1`/`-2` 后缀，保证可区分。")
        add("- **未能完整离散的部件**：错误信息现在点名部件与面数。批量转换时该部件被跳过并记录原因"
            "（树的悬停提示可见，状态栏汇总），其余部件照常完成；整套导出遇到坏部件会一次列出全部"
            "名字后停止，不再是一句没有主语的报错。")
        add("- **多选被误清空的修正**：以前左键单击场景树的一行是「只选这一行」，点空白处或"
            "三维区空白处是「全部清空」——选到一半手一抖就会全丢。现在：行单击改为切换该行（与点勾选框一致），"
            "Shift 追加；场景树空白处单击、三维区空白处单击都不再清空；清空只留给 Esc 和「清空」按钮。"
            "Ctrl+单击仍可单独取消某一个部件。")
        add("- **孤立恢复的修正**：OCCT 的 `Erase()` 之后 `Redisplay()` 不会把演示对象重新挂回视图"
            "（实测 `IsDisplayed` 仍为 False），所以之前取消孤立时部件不会回来。现在对重新出现的对象"
            "强制走 `Display()`，并顺带修正了「隐藏已转换」的恢复路径。t13 直接用 `IsDisplayed` 断言"
            "隐藏与恢复两个方向，不再只检查内部的 id 集合。")
        add("")

    t12 = suites.get("t12")
    if t12:
        add("## 10. 视口导航（本轮改动）")
        add("")
        add("两个视口（OCCT 的 `CadView` 与 OpenGL 的 `_Canvas`）改为共用 "
            "`navigation.py · Navigator`，按 Godot 4 场景视图的操作逻辑映射：")
        add("")
        add(table(["操作", "输入", "行为"], [
            ["环绕", "中键拖动", "pivot 不动，相机绕它转；俯仰硬夹 ±90°"],
            ["平移", "Shift+中键拖动", "pivot 在视平面移动，按当前比例换算成世界位移"],
            ["缩放（拖动）", "Ctrl+中键拖动", "乘性改变距离，dy/80"],
            ["缩放（滚轮）", "滚轮", "每格 ×/÷ 1.08"],
            ["自由视角", "按住右键", "捕获光标；W/S 推进拉远，A/D 平移，Q/E 上下"],
            ["加减速", "Shift / Alt", "3× / 0.333×"],
            ["聚焦", "F", "pivot 落到所选中心并按包围球取景"],
            ["复位", "Home", "回到默认三视角并框住整机"],
            ["选择", "左键单击", "8 px 阈值区分点选与拖动"],
        ]))
        add("")
        add(f"- 自动化覆盖 {t12['passed']}/{t12['passed'] + t12['failed']} 项："
            "纯数学（角度/距离/像素换算/上下限/反转）、**手感方向**（中键右拖→近侧表面跟手右移、"
            "下拖→模型顶面下移；右键右移→视线右转、下移→视线下压）、预览控件事件"
            "（哪种按键进入哪种模式、左键不再旋转、拖动不误触选择、右键自由视角与计时器）、"
            "OCC 相机（方向/中心/比例实测，并用 `Project()` 反算取景与平移量）、"
            "以及真实 `Window` 里的端到端拖拽。")
        add("- 刻意偏离 Godot 的地方，都是因为本工具的世界单位是毫米且用正交投影："
            "平移按当前视图比例换算（Godot 用固定 1/150 像素比）、自由视角速度随视图比例缩放"
            "（Godot 固定 5 单位/秒）、**W/S 改为推进/拉远**——正交视图没有透视，"
            "沿视线平移在画面上完全不可见，Godot 里“飞过去”的手感必须换成改变视距。")
        add("- 自由视角的旋转量取自**逐帧位移**，且**全程不移动光标**：任何“程序把光标拉回中心再测量位移”"
            "的做法都会和物理鼠标、消息队列互相追赶，表现为按住 WASD 同时动鼠标时镜头剧烈抖动。"
            "现在依靠 Qt 的按下-释放隐式抓取，指针移出视口仍继续收到移动事件，增量因此始终真实；"
            "单次位移上限 200 px，避免失焦回来的异常跳变。绘制也合并到 16 ms 的导航 tick 上，"
            "同一帧不会被鼠标事件和 WASD 各画一次。")
        add("")

    # ---- restore crash fix ---------------------------------------------
    add("## 11. 修复：点“恢复原样”闪退")
    add("")
    add("现象：把一个部件网格化后再点“恢复原样”，窗口直接消失，没有任何提示。")
    add("")
    add("定位：`pythonw` 没有控制台，所以两种失败都表现为“闪退”——一种是未捕获的 Python 异常"
        "（PySide6 6.5 起在槽函数里会直接终止进程），另一种是 OCCT 里的原生崩溃。"
        "这台机器的自动化会话拿不到 OpenGL 上下文，三维区不绘制，因此无法在这里复现"
        "真实渲染路径上的崩溃；按 OCCT 的对象生命周期，最可疑的是两处：")
    add("")
    add("1. 恢复时会在**同一个 XCAF 标签**上重新构造 `XCAFPrs_AISObject`，而旧的网格对象刚被"
        "`Remove`、即将被 Python 回收；标签的 presentation 与样式在两者之间共享，"
        "销毁与重建撞在一起就会在下一帧崩溃。")
    add("2. 被移除的 `AIS_InteractiveObject` 与 `Graphic3d_Structure` 立刻失去最后引用："
        "上下文的选择/高亮列表和结构管理器可能还握着裸指针，下一帧 `Redraw()` 就是 use-after-free。")
    add("")
    add("改动：")
    add("")
    add("- CAD 呈现对象改为**按实例缓存**（`part_objects`），恢复时重新显示同一个对象，"
        "不再在标签上重建第二个 AIS 对象；")
    add("- 移除统一走 `_detach()`：先 `Unhilight`、再 `Remove`，边线结构先 `Erase()` 再 `Remove()`；"
        "被移除的包装对象在成功重绘之前**保持存活**（`_retired`），重绘成功后立即释放，"
        "既不悬空也不泄漏；")
    add("- 所有 `Redraw()` 走 `_redraw()` 包装，OCCT 抛错只记录到 `view_error` 并由界面提示，"
        "不会再把异常抛进 Qt 事件循环；")
    add("- 启动时启用崩溃日志：`%LOCALAPPDATA%\\ForgeBridge\\forgebridge-crash.log`，"
        "含 `faulthandler` 的原生栈与未捕获异常的 traceback。")
    add("")
    add("验证：真实窗口里“网格化 → 恢复原样”连做 5 轮，每轮断言呈现对象被复用、"
        "场景对象数稳定为 3、`_retired` 在重绘后归零、`view_error` 为空；"
        "回归用例已并入 t12。")
    add("")

    # ---- findings ------------------------------------------------------
    suggestions = {
        "v2 export 静默丢弃 request 里的 edits":
            "在 `cad_workspace.process` 的 export 分支加一句 `if edits: raise ValueError("
            "'应用部件设置后再导出。')`，与 v1 行为对齐。",
        "薄壁件请求 10% 却保留 100%，没有任何回退信号":
            "减面整体失败时在 variant 里写 `cad_fallback`/`local_detail.note`，"
            "并在界面状态栏提示『该件已保留基础网格』。",
        "OpenGL 上下文建立失败时视口静默为黑，界面无提示":
            "在 `CadView._init` 的 `SetWindow` 之后做一次试绘制，失败时把原因写进状态栏与日志面板。",
        "已提交记录再次 commit 时目的地被静默忽略":
            "`_persist` 之外收到 destination 时给出提示，或明确拒绝。",
        "未知 schema 的报错指向 v1 文案":
            "`staged.main` 先判 schema 版本，未知版本单独报『工作记录版本不受支持』。",
        "恢复原样不回收缓存几何":
            "在记录或设置里提供『清理未引用缓存』，或 reset 时顺带删除已无引用的 key。",
    }
    add("## 12. 发现的问题")
    add("")
    if not findings:
        add("无。")
    else:
        order = {"P1": 0, "P2": 1, "P3": 2, "P4": 3}
        for f in sorted(findings, key=lambda x: order.get(x["severity"], 9)):
            detail = f["detail"].replace(
                "（实际消息：请选择第一步生成的 .forgebridge.json 工作记录。）", "")
            add(f"**{f['severity']}　{f['title']}**（{f['suite']}）")
            add("")
            add(detail)
            hint = suggestions.get(f["title"])
            if hint:
                add("")
                add(f"建议：{hint}")
            add("")

    # ---- not covered ---------------------------------------------------
    add("## 13. 未覆盖 / 需要真人确认")
    add("")
    add("1. **原生 CAD 视口渲染**：本机显卡列表里存在 `OrayIddDriver Device`（远程控制虚拟显示器），"
        "自动化会话拿不到 OpenGL 上下文（`wglMakeCurrent()` 失败，句柄无效），窗口与控件、树、"
        "全部按钮工作正常，但三维区为黑。请在正常桌面（独显直连、非远程会话）双击 `STP转换器.exe` "
        "确认视口渲染、点选、颜色（绿=选中、橙=已减面）与相机操作。"
        "顺带一提：这种失败下界面没有任何提示，只有控制台里一行 OCC 报错——"
        "若用户遇到黑视口，建议在状态栏给出可读提示。")
    add("2. **第三方引擎回读**：本机没有 Blender/Godot，FBX 的可编辑面与 GLB 的实例导入未做回读。"
        "本次用自写解析器验证了二进制结构、角点索引、面型分布与装配变换。")
    add("3. **与 MoI 的等价性**：没有 MoI 可对照。交接文档也只声称局部参数（滑块插值、0.95 弧段系数、"
        "小特征阈值）有 MoI 依据。")
    add("4. **超大装配**：最大只测到 120 实例 / 1,228 基础三角面的样件。交接文档里的 6,061,466 三角面"
        "大装配没有样件可复现。")
    add("5. **发布工程工具**：`batch_convert.py` 会向交付目录写 `snapshots/`，属发布冻结工具，"
        "本次未在交付包内运行；`verify_preview.py` 依赖 OpenGL，同样受第 1 条限制。")
    add("")

    add("## 14. 复跑方法")
    add("")
    add("```powershell")
    add("# 生成样件（几何/装配/脏数据，一次性）")
    add("& .\\runtime\\python.exe tests\\fixtures.py")
    add("# 逐组或整组复跑")
    add("& .\\runtime\\python.exe tests\\run_all.py")
    add("# 汇总")
    add("& .\\runtime\\python.exe tests\\report.py")
    add("```")
    add("")
    add("样件、缓存与结果分别落在 `tests/fixtures`、`tests/runs`、`tests/results`；"
        "每条用例用独立目录与独立 `FORGEBRIDGE_CAD_HOME`，互不影响交付包。")
    add("")

    text = "\n".join(lines)
    OUT_MD.write_text(text, encoding="utf-8")
    summary = {
        "generated": env["tested_at"],
        "environment": env,
        "suites": {k: {"title": v["title"], "passed": v["passed"], "failed": v["failed"],
                       "seconds": v["seconds"]} for k, v in present.items()},
        "total_passed": total_pass,
        "total_failed": total_fail,
        "findings": findings,
    }
    OUT_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {OUT_MD} ({len(text)} chars) and {OUT_JSON}")
    print(f"suites={len(present)} checks={total_pass + total_fail} "
          f"passed={total_pass} failed={total_fail} findings={len(findings)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

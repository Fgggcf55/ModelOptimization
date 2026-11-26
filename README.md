# STP转换器 0.10.0

工业 STEP/STP 模型 → 游戏引擎网格（GLB / FBX）的离线桌面转换器。
按部件设置保留比例与布线方式（全三角面 / 四边+三角 / 允许多边面），
支持装配实例复用、CAD 曲面保留、可编辑多边面与整套导出。

## 目录

| 路径 | 说明 |
|---|---|
| `STP转换器.exe` | 启动入口，引导 `runtime\pythonw.exe -m forgebridge.gui` |
| `Start.cmd` / `Debug.cmd` / `Convert.cmd` | 启动（无控制台）/ 启动（带控制台）/ 命令行转换 |
| `app/forgebridge/` | 程序源码（GUI、CAD 读取、离散、减面、布线、导出） |
| `app/launcher.py` | exe 引导脚本 |
| `runtime/` | 随包 Python 3.12 + PySide6 6.8 + OCCT 7.8 + NumPy 2.3（**未纳入 git**） |
| `licenses/` `third_party/` | 第三方许可与补丁说明 |
| `docs/ai-handoff/` | 交接文档：架构、工作记录、网格化、减面、导出、参数、验证 |
| `docs/技术交接手册.html` | 同一批内容的单文件手册 |
| `tests/` | 自动化测试套件（13 组 983 项）与 `REPORT.md` |
| `batch_convert.py` | 批量命令行（发布冻结工具） |

## 运行

```
STP转换器.exe            # 或 Start.cmd
Convert.cmd --help       # 命令行
```

命令行分步接口：

```
runtime\python.exe -m forgebridge.staged load     <step> <草稿目录>
runtime\python.exe -m forgebridge.staged commit   <记录> <输出.glb> --edits <json>
runtime\python.exe -m forgebridge.staged apply    <记录> --edits <json>
runtime\python.exe -m forgebridge.staged export   <记录> <输出.fbx>
```

## 测试

```
runtime\python.exe tests\run_all.py              # 功能套件（12 组）
runtime\python.exe tests\run_all.py --with-view  # 追加真桌面视口探针
runtime\python.exe tests\report.py               # 生成 tests\REPORT.md
```

每条用例使用独立目录与独立 `FORGEBRIDGE_CAD_HOME`，不会写交付包内容。
已知环境限制：自动化会话没有可用的 OpenGL 上下文，三维视口的实际渲染需在真机确认。

## 打包

```
"C:\Program Files\WinRAR\Rar.exe" a -r -ep1 -m5 -s -ma5 -y ..\STP转换器_0.10.0_<日期>.rar <本目录>
```

`runtime\` 必须随包分发（不随 git），`tests\runs\`、`__pycache__` 不应打包。

## 说明

- 包名、工作记录后缀 `.forgebridge.json`、数据目录 `%LOCALAPPDATA%\ForgeBridge`
  与 `FORGEBRIDGE_CAD_HOME` 保持原命名，旧工作记录可直接打开。
- 单位：STEP 输入按毫米读入，导出统一为米（Y 向上），轴向由「打开模型时的向上轴」决定。

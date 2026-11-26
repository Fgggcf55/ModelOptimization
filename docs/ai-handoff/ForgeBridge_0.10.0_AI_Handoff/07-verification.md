# 07　接手验证与排错

## 从零验证一轮局部工作流

下面是 Windows PowerShell 示例。在解压的 `ForgeBridge_0.10.0` 根目录运行，每次生成新的临时目录，原 STEP 和既有项目不会被覆盖。第一段生成一个直径 20 mm、高 40 mm 的圆柱，不需要下载任何测试模型。也可以把 `$source` 换成自己的 STEP，按表中 ID 指定要处理的部件。几何和分步接口已在 Linux 同版源码上运行；以下 PowerShell 写法未在 Windows 真机上执行。

```powershell
$py = (Resolve-Path '.\runtime\python.exe').Path
$run = Join-Path ([IO.Path]::GetTempPath()) ('ForgeBridge-' + [Guid]::NewGuid())
[void][IO.Directory]::CreateDirectory($run)
$source = Join-Path $run 'cylinder.step'
$draft = Join-Path $run 'draft'
$work = Join-Path $run 'work'
$req = Join-Path $run 'request.json'
$utf8 = New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding = $utf8
$OutputEncoding = $utf8
$env:PYTHONIOENCODING = 'utf-8'

@'
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
import sys
writer = STEPControl_Writer()
assert writer.Transfer(BRepPrimAPI_MakeCylinder(10., 40.).Shape(), STEPControl_AsIs) == IFSelect_RetDone
assert writer.Write(sys.argv[1]) == IFSelect_RetDone
'@ | & $py - $source
if ($LASTEXITCODE -ne 0) { throw '圆柱生成失败' }

function Invoke-Stage([string[]]$StageArgs) {
    $lines = @(& $py -m forgebridge.staged @StageArgs)
    if ($LASTEXITCODE -ne 0) { throw ($lines -join [Environment]::NewLine) }
    $events = @($lines | Where-Object { $_.StartsWith('FORGEBRIDGE:') } |
        ForEach-Object { $_.Substring('FORGEBRIDGE:'.Length) | ConvertFrom-Json })
    $last = $events | Where-Object { $_.event -eq 'done' } | Select-Object -Last 1
    if ($null -eq $last) { throw '工作进程没有返回 done 事件' }
    return $last.result
}
$opened = Invoke-Stage -StageArgs @('load', $source, $draft, '--up', 'z')
$opened.tree | Format-Table id,parent,name,definition,cad_faces
```

对该圆柱，首次打开应见 3 个 CAD 面、0 个转换三角面，草稿中没有 GLB。下段选取圆柱的唯一几何实例。若替换为装配，请根据上表把 `$id` 改为实际实例 ID；按名称选择可能碰到重名零件。

```powershell
$id = [string](@($opened.tree | Where-Object { $_.cad_faces -gt 0 })[0].id)
$edits = @{}
$edits[$id] = @{ ratio = 0.10; mode = 'ngons' }
function Save-Request($data) {
    $json = ConvertTo-Json -InputObject $data -Depth 8
    [IO.File]::WriteAllText($req, $json, $utf8)
}
Save-Request @{ revision=$opened.revision; edits=$edits; output_format='FBX' }
$baseName = Join-Path $run 'assembly.glb'
$saved = Invoke-Stage -StageArgs @('commit', $opened.project, $baseName,
    '--work', $work, '--request', $req)
$saved.scope | ConvertTo-Json -Depth 6

Save-Request @{ revision=$saved.revision; edits=$edits; output_format='FBX' }
$again = Invoke-Stage -StageArgs @('apply', $saved.project, '--work', $work, '--request', $req)
$again.scope | ConvertTo-Json -Depth 6

Save-Request @{ revision=$again.revision; output_format='FBX' }
$file = Join-Path $run 'assembly-final.fbx'
$exported = Invoke-Stage -StageArgs @('export', $again.project, $file,
    '--work', $work, '--request', $req)
$exported.file_counts | ConvertTo-Json -Depth 6
$exported.output
```

`commit` 带 `edits` 时，`assembly.glb` 用作工作记录命名依据。这一步产生 `assembly.glb.forgebridge.json` 并只处理选中的实例；真正整机文件在显式 `export` 时写出。重复执行相同设置应见 `cad_definitions_read=[]`、`computed=0`、`reused=1`。请求文件使用无 BOM 的 UTF-8，以匹配 `staged.main` 的读取方式。

## 一次复核应该留下哪些证据

| 检查 | 在 0.10.0 可对照的结果 |
|---|---|
| 初开与首个部件 | 双把手安装板 8 个节点、7 个有曲面的实例、合计 84 个 CAD 面；初开 0 个转换三角面、草稿 0 个 GLB。左把手 ID 2 对应 CAD 定义 1 |
| 布线与导入 | 仅左把手应用 0.10 自动多边面后，整套为 9,532 个引擎三角面。0.10.0 发布验证在 Godot 4.3 中回读 GLB 和 FBX，均为 7 个网格部件、9,532 个三角面。本次重跑后再用 Blender 4.3.2 回读 FBX，得到 9,369 个可编辑面、7,826 个控制点和 9,532 个三角面 |
| 大装配局部读取 | 发布验证样件 1,685 个节点、1,428 个有曲面的实例、1,314 份独立 CAD 定义。两组各选四个实例，两次分别读 3 份定义；重复第一组读 0 份，复用 4 次。独立工作进程验证时只向它提供这 6 份定义，记录仍含全树 |
| 大装配完整导出 | 同一装配上述两组应用后，按实例计，基础 6,061,466 个三角面，GLB 和 FBX 报告均为 6,047,740 个引擎三角面。该行是发布时的导出报告，大装配的这个数没有在本次重新使用 Godot 回读 |
| 视口与工程 | 发布验证覆盖原生 CAD 的单选、多选、三种显示、绿橙优先级、150% 缩放拾取、相机交互、恢复单件、新旧记录共存及 FBX 跨盘预览。打包的第三方 Windows 库仅做静态完整性校验 |
| 默认路径与替代路径 | 双把手示例的三种角度见 [参数决策](06-parameters.md)；规则曲面、带极点球体与微小凹槽的路径分别见 [CAD 采样](03-cad-meshing.md) 和 [普通网格减面](04-simplification.md) |

对自己的模型，可固定相机和目标显示分辨率，同屏核对原始 CAD、处理后实体、叠加线框，并用目标引擎回读。除了面数，把硬边反光、孔洞是否贯通、装配相对位置、实例数、材质缝和多选状态列入同一轮验收。比较性能时分别记录首次 STEP 解析、首次视图绘制、局部冷／热缓存和显式整机导出时间；不同硬件的单次耗时不可直接比较。

## 从症状找到源码

| 症状 | 第一项检查 | 继续定位 |
|---|---|---|
| 打开文件后就看到大量三角对角线 | 读 `schema`，确认打开的是 STEP/STP 还是 v1 网格记录，再看数据阶段和可视化方式 | `gui.py:261 · Window._switch_mesh`、`cad_view.py:279 · CadView._display` |
| 选一个部件，日志像在读全机 | 检查工作进程动作是否是 `apply`，以及 `scope.selected` 和 `cad_definitions_read`。根节点的叶子集合可能等于整个装配 | `cad_workspace.py:278 · process`、`part_tree.py:63 · PartTree.set_parts` |
| 设置了角度，把手面数却几乎不变 | 检查 `ratio<1`、`surface_parameters`、`cad_fallback` 和 primitive 个数。若绑定前就退出，回退原因可以为空 | `cad_cells.py:206 · bind`、`simplification.py:287 · simplify_glb` |
| 遇到 `NCollection_IndexedMap::FindKey` | 先区分基础 STEP 读取／离散与可选 CAD 重采样。后者对列举的 OCP 异常可局部回退。若基础阶段或导出阶段失败，保留阶段、实例 ID 和错误原文继续排查 | `cad_cells.py:541 · _read_cached_shape`、`cad_source.py:180 · baseline` |
| FBX 在引擎里全是三角形 | 查看实际文件写入报告的 `side_histogram`，再用建模软件以可编辑面方式回读。GPU 导入器可以再次三角化 | `fbx.py:331 · export`、`topology.py:66 · polygon_buffers` |
| 预览正确但整机输出错位、重名件一起变化 | 检查规则键为实例 ID、父子局部变换仅应用一次、Z/Y 转换只在根进行、FBX 辅助节点设置 | `cad_export.py:13 · local_matrix`、`cad_export.py:88 · assemble`、`mesh_variants.py:61 · LayoutScene` |
| 移动工作记录后打不开 | 核对配套目录名、`identity`、是否跨盘保存，确认树条目指向的 XBF 仍存在 | `cad_workspace.py:43 · store_for` |
| 导出报告面数对，结构仍有视觉问题 | 检查端盖内孔、接缝、单精度朝向与强制回退。结构校验、单向距离采样和视觉验收回答的是不同问题 | `output_quality.py:240 · audit`、`fbx.py:196 · _validate_polygon_float32` |

## 交给下一位开发者的修改入口

- 改首开、缓存或选取范围，先走 `staged load → commit → apply → export` 这一条真实入口，同时测试同定义多实例、改同一组两次和修改另一组。
- 改细管密度，先核对 CAD 候选资格、实际角度与共享边分段。改细槽凹陷，先核对真实分支及 `local_detail` 的触发条件。改端盖多边面，优先在平面合并和导出布线上验证，无须一开始就调质量容差。
- 改缓存所代表的几何语义时，检查版本参与的几何键以及旧 `variants.key` 的直接引用方式。用已有记录验证升级，明确是否保留旧结果或需要重新对选中部件应用规则。
- 提交结论应注明源包版本、节点 ID、实际分支、参数、前后计数、冷／热读取量、导出后回读结果，以及尚未实机验证的环境。源码包未附测试模型或开发测试目录；上面的圆柱可就地生成。

[返回阅读入口](README.md)

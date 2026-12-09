# ForgeBridge CAD 铺格 · 新任务从第 321 轮接手

在 GitHub 选择 **Fgggcf55/ModelOptimization → cad-round-321**。最后一次改变实验网格的提交是 `3a647549feeb9ca0c4a3119d9e9604156e86fbd8`；分支上随后增加了本交接和复跑输入。第 321 轮已结案，第 322 轮尚未实施。产品默认转换仍走冻结路径。

## 从干净检出复跑

下列命令以 Linux / Bash 为例。已有检出可直接切到同名远端分支，再从仓库根执行。实验用 Python 3.12、OCP 7.8.1.1、Blender 4.3.2。脚本通过 PATH 调用 `blender`，新环境需提供该可执行文件。几何基准是随仓库提供的 Hull4 def 9 捕获定义 `tests/runs/hull4/out/USSnathonjames01assem.glb.cad/9.xbf`。重新导出再读入 STEP 会改变面分类。

```bash
git clone --branch cad-round-321 --single-branch https://github.com/Fgggcf55/ModelOptimization.git
cd ModelOptimization
git merge-base --is-ancestor 3a647549feeb9ca0c4a3119d9e9604156e86fbd8 HEAD

python3.12 -m venv .venv
export FB_PY="$PWD/.venv/bin/python"
"$FB_PY" -m pip install cadquery-ocp-novtk==7.8.1.1.post1 numpy==2.3.5 shapely==2.1.2 matplotlib==3.11.2
blender --version
export PYTHONPATH=app:tests:tests/_scratch MPLBACKEND=Agg

"$FB_PY" tests/_scratch/def_tris.py 9
prior=tests/fixtures/cad-handoff/r320/hull4-r320-ngons.fbx
out=$(mktemp -d)
"$FB_PY" tests/_scratch/_r321_guard_final_shared_station.py "$out" "$prior"
fbx="$out/hull4-r321-ngons.fbx"
sha256sum "$fbx"
"$FB_PY" tests/_scratch/_hull4_physical_wire.py "$fbx"
"$FB_PY" tests/_scratch/_hull4_protected_column.py "$prior" "$fbx"
"$FB_PY" tests/_scratch/_hull4_fbx_grade.py "$fbx"
blender -b --python-exit-code 1 -P tests/_scratch/_hull4_display_glb.py -- "$fbx" "$out/display.glb"
```

`def_tris.py 9` 应输出 **1448**。随分支保存的 R320 输入仅有实际多边面 FBX、同名的面归属表 `.owners.npz` 和导出所需的 `hull4-def9.glb`。请保持三者同目录。复跑脚本会校验 FBX 与归属表的配对；生成的 R321 FBX 的 SHA-256 为 `375e9fcc0b8d07c9f568a6d4edbb354097242d401d751c73eb91627643a9cff7`。新实验可直接读取该输出及同目录的归属表、GLB。对比图在 `$out/hull4-r321-comparison.png`，左侧为 MoI OBJ，右侧为实际 FBX 回读的可编辑多边面。

## 第 321 轮验收记录

两列匹配率按内线长度加权。1 mm 指三维距离容差，方向偏差上限 5°；逐面归一化 UV 匹配率另计。

| Hull4 区域 | MoI 面数 | FBX 面数 | MoI → FBX（1 mm） | FBX → MoI（1 mm） |
|---|---:|---:|---:|---:|
| 整件 | 481 | 484 | 99.7174% | 98.3440% |
| 面 24 | 77 | 77 | 99.8503% | 99.8306% |
| 面 25 | 77 | 77 | 99.2522% | 99.1858% |
| 面 26 | 13 | 15 | 100.0000% | 85.0628% |
| 面 28 | 13 | 14 | 100.0000% | 92.0009% |

第 321 轮仅改变面 23 上一个 21 边面的循环起点。新增边界点 **0**；31 个 CAD 面的边界连接关系通过检查，面 24、25 末列各 45 条受保护内线均保留。Blender 回读得到 2,803 个显示三角，整件到 CAD 的采样峰值由 14.477 mm 降至 **13.885 mm**，超过 14.4705 mm 的显示三角为 **0**。FBX → GLB → Blender 最大配对顶点漂移 0.001192 mm。31 面逐项结果、轮廓偏差与 UV 评分见[第 321 轮实测记录](docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/141-cad-handoff-r321.md)。

## 恢复优化时先做什么

1. 从本分支另开 `cad-round-322`。建议先定位面 26 比 MoI 多出的两个面，面 28 留作对照。核查原生裁剪环和邻面共享边，再验证一次合并。所有格线由 CAD 曲面、节点与边界推导，MoI OBJ 仅用于评分和绘图。
2. 同一 Hull4、12°、中点 0.50，沿用第 196 轮裁剪器，保护面 24、25 已通过的布线。每轮只改变一个变量。先验证共享边、绕向和覆盖，再读回实际 FBX，记录双向内线匹配率、可编辑面数、新增边界点、局部 P95 / 最大偏差与整件峰值。出现偏差就记录并保留上一轮候选。
3. 正式入口的冻结回归是 def 9 = 1448；12° / 0.50 为 1539 个三角；30° / 0.01 且 `FB_PAVE_FLOOR=1` 为 922 个三角。这些数字属于产品基线。候选接入正式路径后，须重跑两个角度并复核误差，方可考虑更新默认值。产品基线及历史实测见[第 197 轮记录](docs/ai-handoff/ForgeBridge_0.10.0_AI_Handoff/17-cad-handoff-r197.md)。
4. 每轮实测后更新交接并本地 commit。对比图采用左 MoI、右 ForgeBridge，显示可编辑多边面的边。图片、结果 JSON 留在运行目录。后续推送等用户指示。

**可复制到新任务的首条消息**

> 接手 Fgggcf55/ModelOptimization 的 cad-round-321 分支。先读根目录 CAD-HANDOFF.md，在干净检出中复跑 def 9 和第 321 轮，核对 FBX 哈希、双向线位与共享边，再从该分支开始第 322 轮。先处理 Hull4 面 26，使用可编辑多边面，对比图左 MoI、右 ForgeBridge。实测后本地提交，等我要求再推 GitHub。

# 第 215 轮 · CAD 边界采样对内部行的影响范围

先将第 214 轮推送到 GitHub，随后 `git ls-remote --exit-code origin refs/heads/cad-round-214` 返回 `a23830f85c25dac9a7a8a92ae9dfc73296df1a57`。以该提交为起点建立本地第 215 轮。继续固定面 24/25、中点 0.50、12°、每面 79 面和第 214 轮的间距插值。

只改变边界间隔的计量在面内部的作用范围。单元贴边时仍计实际跨过的离散段数；离开该侧时，将离散段数超过分数索引差的部分乘 exp(−d/p)，d 为从单元近侧至该 CAD 边的三维弦距，p 是同一参数范围的边长估计除以分数段数。边长以起点、中点、终点两段弦长之和估计。两侧分别计算后再按第 214 轮规则插值间距。MoI 仅在生成后用于对照和评分。

| 实际多边面 FBX 指标 | 第 214 轮 | 第 215 轮 |
|---|---:|---:|
| 每个目标面面数（MoI 各 77） / 末列纵线位置数 | 79 / 5 | 79 / 5 |
| MoI → FBX 整面内线匹配，两面相同 | 93.4763% | 92.5311% |
| FBX → MoI 整面内线匹配，面 24 / 25 | 93.2690% / 93.2703% | 93.0609% / 93.0623% |
| 末列全部内线 MoI → FBX / FBX → MoI | 93.0833% / 89.2269% | 90.6981% / 88.9065% |
| 末列纵线 MoI → FBX / FBX → MoI | 98.6911% / 91.7993% | 95.5554% / 91.4561% |
| Blender 局部最大采样偏差，面 24 / 25（mm） | 15.502691 / 15.753889 | 15.502691 / 15.753889 |

U≈0.885 的短线由 V≈0.427 提前至 V≈0.292，MoI 对应终点为 0.427。U≈0.940 的短线仍止于 0.153。三条偏长纵线 U≈0.922、0.960、0.979 的终点仍为 1.000、0.702、0.427，各比参考多一行。两面结果一致。本轮退回第 214 轮作为布线基准，第 215 轮提交仅作为实测对照。

整件回读 729 面（MoI 481），其中三角 280、四边 299、五边及以上 150。原 CAD 共享边 7 条、41 段，结果为 74 段，新增 33 个边内点；回读核查控制点和反向绕序通过，最大同步位移 1.765 mm。两个目标面各有 6 条内线连到同一三维尖点，双向最大最近夹角均为 2.017°。Blender 4.3.2 回读无需网格修补，12° def 9 自检为 1,448。完整候选 12°/30° 整件回归尚待验证。

## 复跑

在仓库根使用 Python 3.12 + OCP 7.8.1.1。局部图上排为第 214 轮，下排为第 215 轮，左侧 MoI，右侧 ForgeBridge 实际 FBX。

```bash
export PYTHONPATH=app:tests MPLBACKEND=Agg
"$FB_PY" tests/_scratch/_r215_edge_reach.py /tmp/r215
fbx=/tmp/r215/hull4-r215-ngons.fbx
prior=/tmp/r214/hull4-r214-ngons.fbx
"$FB_PY" tests/_scratch/_hull4_tip_score.py "$fbx" 79 79 --compare "$prior" --labels R214 R215 --vertical-runs --png /tmp/r215/tip.png
"$FB_PY" tests/_scratch/_hull4_tip_score.py "$fbx" 79 79 --compare "$prior" --labels R214 R215 --uv-window .863 .945 -.009 .49 --png /tmp/r215/short.png
"$FB_PY" tests/_scratch/_hull4_pole_fan.py "$prior" "$fbx" 79 /tmp/r215/physical.png --labels R214 R215
"$FB_PY" tests/_scratch/_hull4_blender_deviation.py "$fbx" 79 79
```

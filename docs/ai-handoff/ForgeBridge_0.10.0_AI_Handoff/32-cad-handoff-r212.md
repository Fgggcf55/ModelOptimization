# 第 212 轮 · 用 CAD 边界采样间距分配尖端细分

从第 211 轮的 `59102f9` 开始，固定 Hull4 面 24/25、中点 0.50、12°、原生裁剪域、每面 79 面预算、断点位置规则和五条等参探测线。本轮只改变与塌缩边相接的主列内的细分优先级。通过 CAD 检出末列和它两侧的两条连续等参边，分别把单元起止参数换算为采样点的分数索引。索引差表示该单元在对应边上跨过多少采样间隔。在两侧之间按单元中心位置线性插值，当结果大于 1 时，以该值乘原来朝尖点方向的细分分数。未读取 MoI 坐标生成候选。两侧 CAD 边总段数分别为 15 和 4，权重使用单元覆盖范围内的实际采样间距。

| Hull4 实际多边面 FBX | 第 211 轮 | 第 212 轮 |
|---|---:|---:|
| 每个目标面多边面数，MoI 各 77 | 79 | 79 |
| 两面 MoI → FBX 整面内线 | 91.5914% | 92.8160% |
| FBX → MoI 整面内线，面 24 / 25 | 90.0452% / 90.0473% | 90.7020% / 90.7040% |
| 末列全部内线，MoI → FBX / FBX → MoI | 83.7828% / 82.9598% | 86.8731% / 83.9520% |
| 末列纵向内线，MoI → FBX / FBX → MoI | 84.2305% / 93.3643% | 88.2931% / 88.7514% |
| Blender 局部最大采样偏差，两面均为（mm） | 13.565344 | 13.565344 |

实际回读中，面 24、25 的最右主列均新增了从底边到 V=0.153 的 U≈0.885 纵线。MoI 相应内线位于 U≈0.887，延伸至 V=0.427。另一条 U≈0.944 的短线仍缺。U≈0.960 的纵线原先与 MoI 均止于 V≈0.562，本轮延至 V≈0.702，纵线单独统计的反向匹配率下降。最终 ForgeBridge 四个站位为 U≈0.885、0.922、0.960、0.979，终点 V≈0.153、1.000、0.702、0.153。MoI 有五个站位。整面与末列的双向总匹配率均有改善。

整件 FBX 729 面（MoI 481），含 280 个三角面、285 个四边面、164 个五边及以上面。7 条共享边由原 CAD 边的 41 段增至 78 段，新增 37 个边内分点，双侧控制点和反向绕序均通过回读核验。最大共享点同步位移 1.765 mm。面 24、25 各有 6 条内线汇入三维尖点，MoI 也为 6 条，双向最大最近方向夹角均为 3.163°。冻结 12° def 9 自检为 1,448。仍为实验候选，完整 12°/30° 整件回归尚待验证。

## 复跑

使用 Python 3.12 + OCP 7.8.1.1，在仓库根运行。MoI 在左，ForgeBridge 在右。局部图上排第 211 轮，下排第 212 轮。

```bash
export PYTHONPATH=app:tests MPLBACKEND=Agg
"$FB_PY" tests/_scratch/_r212_edge_density.py /tmp/r212
fbx=/tmp/r212/hull4-r212-ngons.fbx
prior=/tmp/r211/hull4-r211-ngons.fbx
"$FB_PY" tests/_scratch/_hull4_tip_score.py "$fbx" 79 79 --compare "$prior" --labels R211 R212 --vertical-runs --png /tmp/r212/tip.png
"$FB_PY" tests/_scratch/_hull4_tip_score.py "$fbx" 79 79 --compare "$prior" --labels R211 R212 --uv-window .865 .956 -.009 .45 --png /tmp/r212/short.png
"$FB_PY" tests/_scratch/_hull4_pole_fan.py "$prior" "$fbx" 79 /tmp/r212/physical.png --labels R211 R212
"$FB_PY" tests/_scratch/_hull4_blender_deviation.py "$fbx" 79 79
```

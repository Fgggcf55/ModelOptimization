# ForgeBridge CAD 铺格交接 · 第 200 轮

本轮建立实物导出的双列视觉基线。模型为 Hull4 def 9，ForgeBridge 采用中点 0.50、12° 和多边面。左列从已归档的 MoI 12° OBJ 读取多边形，右列从本轮新导出的二进制 ForgeBridge FBX 回读多边形。整件共用同一物理视角和比例，面 24/25 分别共用同一归一化 UV 视窗。云端这次未运行 MoI 生成新 OBJ。

## 实测

ForgeBridge 从已存的 def 9 CAD 定义运行部件的基线生成、CAD 铺格和 FBX 写出。FBX 解析后逐面核对角点及次序，并通过源三角形绑定到原 CAD 面。独立用 Blender 4.3.2 导入，同样读到 1,094 个多边面。配套 GLB 有 1,539 个三角形。

| 比较范围 | MoI 多边面 | ForgeBridge FBX 多边面 | MoI → FBX 内线 | FBX → MoI 内线 |
|---|---:|---:|---:|---:|
| Hull4 def 9 整件 | 481 | 1,094 | — | — |
| CAD 面 24 | 77 | 258 | 37.2180% | 12.2678% |
| CAD 面 25 | 77 | 265 | 37.9505% | 12.7081% |

匹配沿用第 196 轮的长度加权规则，归一化 UV 距离 ≤0.01、方向差 ≤5°，每段取 100 个中点。逐 CAD 面的面数差绝对值之和为 633，其中面 24/25 就占 369。右侧放大图显示两面裁剪区的三角边仍然密集，而左侧在这些区域保留较长的横纵布线。后续局部试验可用第 196 轮的 87 面裁剪网格评估接缝，再与这份产品 FBX 基线对照。

本轮提交复跑脚本和交接记录。生成的图片、FBX 和 GLB 输出到指定目录。第 200 轮未修改产品铺格或默认设置。

## 复跑

在仓库根目录使用 Python 3.12、OCP 7.8.1.1、NumPy、Shapely 2.1 和 Matplotlib。将 `FB_PY` 指向已安装依赖的解释器。

```bash
export FB_PY="$(command -v python3.12)"
PYTHONPATH=app:tests MPLBACKEND=Agg "$FB_PY" \
  tests/_scratch/_r200_hull4_compare.py /tmp/forgebridge-r200
```

打开输出目录中的 `hull4-r200-wire-comparison.png`。每次复跑的第一行是整件，下面两行是 CAD 面 24、25。

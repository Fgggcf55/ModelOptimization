"""Run every suite in order and report a compact summary.

Usage (from the delivered package root, or anywhere):
    runtime\\python.exe tests\\run_all.py            # functional suites
    runtime\\python.exe tests\\run_all.py --with-view # also the desktop viewport probe
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SUITES = [
    ("t01_import.py", "导入与场景树"),
    ("t02_validation.py", "参数校验"),
    ("t03_routes.py", "几何路线"),
    ("t04_topology.py", "布线模式"),
    ("t05_export.py", "GLB/FBX 导出"),
    ("t07_lifecycle.py", "工作记录生命周期"),
    ("t08_quality.py", "几何质量"),
    ("t09_gui.py", "GUI 交互"),
    ("t10_performance.py", "性能"),
    ("t11_cli.py", "整文件命令行"),
    ("t12_nav.py", "Godot 风格导航"),
    ("t13_features.py", "场景树与视口控制"),
    ("t15_mesh_edit.py", "手工编辑网格"),
    ("t16_paving.py", "288 铺格一致性"),
    ("t17_paving_edge.py", "切线压在孔边上"),
    ("t18_paving_pieces.py", "一侧断开时是多片"),
    ("t19_paving_weld.py", "相切处两个折返点是一个夹点"),
    ("t20_cad_cells_degenerate.py", "塌成一点的 CAD 边不拖垮等参网格"),
    ("t21_multi_colour_bind.py", "分面颜色拆成多个 primitive 时 CAD 曲面绑不上"),
    ("t22_cad_connectivity.py", "重建网格与源三角化的连通性判据"),
    ("t23_batch_cad_path.py", "batch_convert 的减面比例真的走 CAD 路径"),
    ("t24_strip_face_guard.py", "条带不得把弯曲面一格里跨过去"),
    ("t25_band_paving.py", "单格方向的面按自己的格数铺成行带"),
    ("t26_glb_replace_retry.py", "GLB 发布遇到占用时会重试"),
]


def main(argv):
    with_view = "--with-view" in argv
    only = [a for a in argv if a.startswith("t")]
    plan = [(f, t) for f, t in SUITES if not only or any(o in f for o in only)]
    if with_view:
        plan.append(("t09b_view.py", "真桌面视口"))
    from fblib import PY

    results = []
    for script, title in plan:
        print(f"\n=== {script}\u3000{title} ===", flush=True)
        started = time.time()
        proc = subprocess.run([str(PY), str(HERE / script)], cwd=str(HERE))
        results.append((script, proc.returncode, time.time() - started))
    print("\n=== 汇总 ===")
    for script, code, seconds in results:
        print(f"  {'OK  ' if code == 0 else 'FAIL'} {script:22s} {seconds:6.1f}s")
    failed = [r for r in results if r[1] != 0]
    print(f"\n{len(results) - len(failed)}/{len(results)} 组通过")
    print("运行 report.py 生成报告")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

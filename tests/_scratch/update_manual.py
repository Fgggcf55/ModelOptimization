from pathlib import Path
import os
import stat

path = Path(r"D:\三库\开发库\Moi工具\ForgeBridge_0.10.0_技术交接手册.html")
old = (
    "<p>左键拖动旋转，选中时以所选包围盒中心为旋转参照；中键或右键拖动平移，"
    "滚轮以光标为中心缩放，双击或 F 聚焦，Home 重置，Esc 清空选择。"
    "高 DPI 下命中坐标乘以 <code>devicePixelRatioF()</code>。"
    "若画面能显示却点不准，先检查此换算和树里使用的实例 ID。源码见 "
    "<code>cad_view.py:364 · CadView._xy</code>、"
    "<code>cad_view.py:391 · CadView.mouseMoveEvent</code>、"
    "<code>cad_view.py:421 · CadView.wheelEvent</code>。</p>"
)
new = (
    "<p>视口导航按 Godot 4 的场景视图手感：<strong>中键拖动环绕</strong>（pivot 不动）、"
    "<strong>Shift+中键平移</strong>、<strong>Ctrl+中键拖动缩放</strong>、"
    "<strong>滚轮每格 ×/÷ 1.08</strong>；<strong>按住右键</strong>进入自由视角"
    "（鼠标被捕获、光标隐藏），<code>WASD</code> 前后左右、<code>Q/E</code> 上下，"
    "<code>Shift</code> 加速 3 倍、<code>Alt</code> 减速到 1/3。单击选择，"
    "<code>F</code> 聚焦所选，<code>Home</code> 回到默认视角并查看整个装配，"
    "<code>Esc</code> 停止导航并清空选择。俯仰硬夹 ±90°、无 roll；缩放是乘性的；"
    "平移按当前视图比例换算成世界位移，所以毫米级零件上也是“抓哪移哪”。"
    "自由视角期间松开右键会丢弃随后的一帧位移，避免光标跳变把镜头甩飞。"
    "两个视口（OCCT 的 <code>CadView</code> 和 OpenGL 的 <code>_Canvas</code>）共用 "
    "<code>navigation.py</code> 的 <code>Navigator</code> 一套状态与数学，"
    "只是分别把结果写进 <code>V3d_View.Camera()</code> 与自建的视图/投影矩阵。"
    "高 DPI 下命中坐标乘以 <code>devicePixelRatioF()</code>。"
    "若画面能显示却点不准，先检查此换算和树里使用的实例 ID。源码见 "
    "<code>navigation.py:54 · Navigator</code>、"
    "<code>cad_view.py:470 · CadView.mousePressEvent</code>、"
    "<code>cad_view.py:545 · CadView.wheelEvent</code>、"
    "<code>preview.py:367 · _Canvas.mouseMoveEvent</code>。</p>"
)

raw = path.read_bytes()
text = raw.decode("utf-8")
if old not in text:
    raise SystemExit("paragraph not found")
text = text.replace(old, new)
mode = path.stat().st_mode
os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
path.write_bytes(text.encode("utf-8"))
os.chmod(path, mode)
print("updated", path, path.stat().st_size, "bytes; read-only:", not (path.stat().st_mode & stat.S_IWRITE))

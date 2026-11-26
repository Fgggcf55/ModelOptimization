from pathlib import Path
import os
import stat

APP = Path(r"D:\三库\开发库\Moi工具\ForgeBridge_0.10.0_Windows_x64_Runtime_Source\ForgeBridge_0.10.0")
DOC = Path(r"D:\三库\开发库\Moi工具\ForgeBridge_0.10.0_AI交接文档\ForgeBridge_0.10.0_AI_Handoff\01-architecture.md")
HTML = Path(r"D:\三库\开发库\Moi工具\ForgeBridge_0.10.0_技术交接手册.html")

FLY_OLD_SHORT = "WASD 前后左右，Q/E 上下"
FLY_NEW_SHORT = "W/S 推进拉远，A/D 平移，Q/E 上下"

edits = [
    (APP / "app/forgebridge/cad_view.py", [
        ("'右键按住自由视角（WASD 前后左右，Q/E 上下，Shift 加速）\\n'",
         "'右键按住自由视角（W/S 推进拉远，A/D 平移，Q/E 上下，Shift 加速）\\n'"),
    ]),
    (APP / "app/forgebridge/preview.py", [
        ("'按住右键自由视角（WASD 前后左右，Q/E 上下，Shift 加速、Alt 减速）\\n'",
         "'按住右键自由视角（W/S 推进拉远，A/D 平移，Q/E 上下，Shift 加速、Alt 减速）\\n'"),
        ("'按住右键后用 WASD 前后左右、Q/E 上下（Shift 加速、Alt 减速），'",
         "'按住右键后用 W/S 推进拉远、A/D 平移、Q/E 上下（Shift 加速、Alt 减速），'"),
    ]),
    (APP / "app/forgebridge/gui.py", [
        ("'按住右键自由视角：WASD 前后左右，Q/E 上下，Shift 加速、Alt 减速\\n'",
         "'按住右键自由视角：W/S 推进拉远，A/D 平移，Q/E 上下，Shift 加速、Alt 减速\\n'"),
        ("msg='模型已打开。中键旋转 · Shift+中键平移 · 滚轮缩放 · 按住右键自由视角 · 单击选择部件。'",
         "msg='模型已打开。中键拖动旋转 · Shift+中键平移 · 滚轮缩放 · 按住右键自由视角（W/S 推进）· 单击选择。'"),
    ]),
    (DOC, [
        ("`WASD` 前后左右、`Q/E` 上下，`Shift` 加速 3 倍、`Alt` 减速到 1/3。",
         "`W/S` 推进/拉远、`A/D` 左右平移、`Q/E` 上下，`Shift` 加速 3 倍、`Alt` 减速到 1/3"
         "（正交视图没有透视，沿视线的平移看不出来，所以 W/S 改为改变视距，等于推近/拉远）。"
         "中键水平方向是"
         "“抓着模型转”——近侧表面跟着光标走，与竖直方向一致。"),
    ]),
]

for path, pairs in edits:
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    mode = path.stat().st_mode
    changed = False
    for old, new in pairs:
        if old not in text:
            raise SystemExit(f"NOT FOUND in {path.name}: {old[:60]}")
        text = text.replace(old, new)
        changed = True
    if changed:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        path.write_bytes(text.encode("utf-8"))
        os.chmod(path, mode)
        print("updated", path.name, path.stat().st_size, "read-only:", not (mode & stat.S_IWRITE))

# HTML manual
raw = HTML.read_bytes()
text = raw.decode("utf-8")
mode = HTML.stat().st_mode
html_pairs = [
    ("<code>WASD</code> 前后左右、<code>Q/E</code> 上下，<code>Shift</code> 加速 3 倍、"
     "<code>Alt</code> 减速到 1/3。",
     "<code>W/S</code> 推进/拉远、<code>A/D</code> 左右平移、<code>Q/E</code> 上下，"
     "<code>Shift</code> 加速 3 倍、<code>Alt</code> 减速到 1/3"
     "（正交视图没有透视，沿视线的平移看不出来，所以 W/S 改为改变视距，等于推近/拉远）。"
     "中键水平方向是“抓着模型转”——近侧表面跟着光标走，与竖直方向一致。"),
]
for old, new in html_pairs:
    if old not in text:
        raise SystemExit("NOT FOUND in html: " + old[:60])
    text = text.replace(old, new)
os.chmod(HTML, stat.S_IWRITE | stat.S_IREAD)
HTML.write_bytes(text.encode("utf-8"))
os.chmod(HTML, mode)
print("updated", HTML.name, "read-only:", not (mode & stat.S_IWRITE))

"""Add Chinese captions to the rendered comparison sheets via System.Drawing."""
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "_out"
TMP = Path("C:/Users/12345/AppData/Local/Temp/fbimg")

SHEETS = [
    dict(src="overview11.png", dst="fig1_overview.png", pad_top=64, pad_bottom=48,
         left=("源 CAD 三角化", "245,010 三角面 · 177,304 顶点"),
         right=("铺格重建", "96,002 三角面 · 67,970 顶点"),
         foot="同一视角 · 同一正交投影　　表面积 1.864 m² → 1.863 m²（−0.05%）　　三角面 −60.8%"),
    dict(src="zoom_tube11.png", dst="fig2_tube.png", pad_top=60, pad_bottom=40,
         left=("源 CAD 三角化", "散热孔与圆盘细部"),
         right=("铺格重建", "同一区域 · 12° 弦高 0.1 mm"),
         foot="局部放大：孔缘与圆柱面在铺格后变得更规整，形状与位置保持一致"),
    dict(src="zoom_body11.png", dst="fig3_body.png", pad_top=60, pad_bottom=40,
         left=("源 CAD 三角化", "机匣与弹链结构"),
         right=("铺格重建", "同一区域 · 12° 弦高 0.1 mm"),
         foot="局部放大：薄片与加强筋的边缘由三角化噪声变为连续格子"),
]


def ps_str(s):
    return "'" + s.replace("'", "''") + "'"


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    for sheet in SHEETS:
        shutil.copyfile(OUT / sheet["src"], TMP / sheet["src"])
    lines = ["Add-Type -AssemblyName System.Drawing",
             "$ErrorActionPreference = 'Stop'"]
    for s in SHEETS:
        src = str(TMP / s["src"]).replace("/", "\\")
        dst = str(TMP / s["dst"]).replace("/", "\\")
        top, bot = s["pad_top"], s["pad_bottom"]
        lines.append(f"$img = [System.Drawing.Image]::FromFile('{src}')")
        lines.append(f"$w = $img.Width; $h = $img.Height")
        lines.append(f"$bmp = New-Object System.Drawing.Bitmap($w, ($h + {top} + {bot}))")
        lines.append("$g = [System.Drawing.Graphics]::FromImage($bmp)")
        lines.append("$g.Clear([System.Drawing.Color]::White)")
        lines.append("$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias")
        lines.append("$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::ClearTypeGridFit")
        lines.append(f"$g.DrawImage($img, 0, {top}, $w, $h)")
        lines.append("$head = New-Object System.Drawing.Font('Microsoft YaHei UI', 19, [System.Drawing.FontStyle]::Bold)")
        lines.append("$sub = New-Object System.Drawing.Font('Microsoft YaHei UI', 12)")
        lines.append("$foot = New-Object System.Drawing.Font('Microsoft YaHei UI', 12)")
        lines.append("$ink = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(28,34,45))")
        lines.append("$grey = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(96,104,118))")
        lines.append("$fmt = New-Object System.Drawing.StringFormat")
        lines.append("$fmt.Alignment = [System.Drawing.StringAlignment]::Center")
        lines.append("$fmt.LineAlignment = [System.Drawing.StringAlignment]::Center")
        lines.append(f"$half = [int](($w - 12) / 2)")
        lines.append("$cx1 = [float]($half / 2)")
        lines.append("$cx2 = [float]($half + 12 + $half / 2)")
        f1 = ps_str(s["left"][0])
        f1s = ps_str(s["left"][1])
        f2 = ps_str(s["right"][0])
        f2s = ps_str(s["right"][1])
        lines.append(f"$t1 = {f1}; $t1s = {f1s}; $t2 = {f2}; $t2s = {f2s}")
        lines.append("$r1 = New-Object System.Drawing.RectangleF(($cx1 - 240), 4, 480, 26)")
        lines.append("$r1s = New-Object System.Drawing.RectangleF(($cx1 - 260), 32, 520, 22)")
        lines.append("$r2 = New-Object System.Drawing.RectangleF(($cx2 - 240), 4, 480, 26)")
        lines.append("$r2s = New-Object System.Drawing.RectangleF(($cx2 - 260), 32, 520, 22)")
        lines.append("$g.DrawString($t1, $head, $ink, $r1, $fmt)")
        lines.append("$g.DrawString($t1s, $sub, $grey, $r1s, $fmt)")
        lines.append("$g.DrawString($t2, $head, $ink, $r2, $fmt)")
        lines.append("$g.DrawString($t2s, $sub, $grey, $r2s, $fmt)")
        foot = ps_str(s["foot"])
        lines.append(f"$ft = {foot}")
        lines.append(f"$rf = New-Object System.Drawing.RectangleF(0, ($h + {top} + 4), $w, 36)")
        lines.append("$g.DrawString($ft, $foot, $grey, $rf, $fmt)")
        lines.append(f"$bmp.Save('{dst}', [System.Drawing.Imaging.ImageFormat]::Png)")
        lines.append("$g.Dispose(); $bmp.Dispose(); $img.Dispose()")
    script = TMP / "caption.ps1"
    script.write_text("\n".join(lines), encoding="utf-8-sig")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-File", str(script)], check=True)
    for s in SHEETS:
        shutil.copyfile(TMP / s["dst"], OUT / s["dst"])
        print("wrote", OUT / s["dst"])


if __name__ == "__main__":
    main()

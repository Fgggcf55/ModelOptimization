"""Caption the three-way Hull4 sheet (source / ours / MoI) with System.Drawing."""
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "_out"
TMP = Path("C:/Users/12345/AppData/Local/Temp/fbimg3")

SRC = "fig3way_hull4.png"
DST = "fig_hull4_3way.png"
ROW_H = 300
GAP = 10
PAD_LEFT = 236
PAD_TOP = 92
PAD_BOTTOM = 60

LABELS = [
    ("源 CAD 三角化", None),
    ("我们的铺格 12°", None),
    ("MoI 自己导出 12°", None),
]


def counts():
    """Triangle and vertex counts of the three meshes the sheet renders."""
    import sys

    import numpy as np

    sys.path.insert(0, str(HERE))
    from render11 import OUT as O, triangles

    out = []
    for name in ("base9.glb", "var9_ngons.glb"):
        p, t = triangles(O / name)
        e = np.concatenate([
            np.linalg.norm(p[t[:, 0]] - p[t[:, 1]], axis=1),
            np.linalg.norm(p[t[:, 1]] - p[t[:, 2]], axis=1),
            np.linalg.norm(p[t[:, 2]] - p[t[:, 0]], axis=1),
        ])
        out.append((len(t), len(p), e))
    P, F = [], []
    for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            P.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
    P = np.array(P) / 1000.0
    e = []
    for f in F:
        for k in range(len(f)):
            e.append(np.linalg.norm(P[f[(k + 1) % len(f)]] - P[f[k]]))
    out.append((len(F), len(P), np.array(e)))
    return out


def q(s):
    return "'" + s.replace("'", "''") + "'"


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    (src_tris, src_verts, _), (our_tris, our_verts, our_e), (moi_f, moi_v, moi_e) = counts()
    labels = [
        ("源 CAD 三角化", "%s 三角面 · %s 顶点" % (f"{src_tris:,}", f"{src_verts:,}")),
        ("我们的铺格 12°", "%s 三角面 · %s 顶点" % (f"{our_tris:,}", f"{our_verts:,}")),
        ("MoI 自己导出 12°", "%s 个多边形 · %s 顶点" % (f"{moi_f:,}", f"{moi_v:,}")),
    ]
    shutil.copyfile(OUT / SRC, TMP / SRC)
    src = str(TMP / SRC).replace("/", "\\")
    dst = str(TMP / DST).replace("/", "\\")
    lines = [
        "Add-Type -AssemblyName System.Drawing",
        "$ErrorActionPreference = 'Stop'",
        f"$img = [System.Drawing.Image]::FromFile('{src}')",
        "$w = $img.Width; $h = $img.Height",
        f"$bmp = New-Object System.Drawing.Bitmap(($w + {PAD_LEFT}), ($h + {PAD_TOP} + {PAD_BOTTOM}))",
        "$g = [System.Drawing.Graphics]::FromImage($bmp)",
        "$g.Clear([System.Drawing.Color]::White)",
        "$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::ClearTypeGridFit",
        f"$g.DrawImage($img, {PAD_LEFT}, {PAD_TOP}, $w, $h)",
        "$title = New-Object System.Drawing.Font('Microsoft YaHei UI', 21, [System.Drawing.FontStyle]::Bold)",
        "$head = New-Object System.Drawing.Font('Microsoft YaHei UI', 15, [System.Drawing.FontStyle]::Bold)",
        "$sub = New-Object System.Drawing.Font('Microsoft YaHei UI', 11)",
        "$foot = New-Object System.Drawing.Font('Microsoft YaHei UI', 11)",
        "$ink = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(28,34,45))",
        "$grey = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(96,104,118))",
        "$fmtL = New-Object System.Drawing.StringFormat",
        "$fmtL.Alignment = [System.Drawing.StringAlignment]::Near",
        "$fmtL.LineAlignment = [System.Drawing.StringAlignment]::Center",
        "$fmtC = New-Object System.Drawing.StringFormat",
        "$fmtC.Alignment = [System.Drawing.StringAlignment]::Center",
        "$fmtC.LineAlignment = [System.Drawing.StringAlignment]::Center",
        "$rt = New-Object System.Drawing.RectangleF(16, 20, ($w + 200), 34)",
        "$g.DrawString('Hull4（NAUO17）三种网格对照', $title, $ink, $rt, $fmtL)",
    ]
    for i, (name, detail) in enumerate(labels):
        y = PAD_TOP + i * (ROW_H + GAP) + ROW_H / 2 - 26
        lines.append(f"$r1 = New-Object System.Drawing.RectangleF(18, {y}, 210, 24)")
        lines.append(f"$r2 = New-Object System.Drawing.RectangleF(18, {y + 26}, 210, 22)")
        lines.append(f"$g.DrawString({q(name)}, $head, $ink, $r1, $fmtL)")
        lines.append(f"$g.DrawString({q(detail)}, $sub, $grey, $r2, $fmtL)")
    foot = "同一视角 · 同一正交投影　　表面积 %.2f / %.2f / %.2f m²　　文件：11.3dm 里的 Hull4" % (61.49, 60.89, 61.77)
    lines.append("$rf = New-Object System.Drawing.RectangleF(16, ($h + %d + 12), ($w + 200), 30)" % PAD_TOP)
    lines.append(f"$g.DrawString({q(foot)}, $foot, $grey, $rf, $fmtL)")
    lines.append(f"$bmp.Save('{dst}', [System.Drawing.Imaging.ImageFormat]::Png)")
    lines.append("$g.Dispose(); $bmp.Dispose(); $img.Dispose()")
    script = TMP / "caption.ps1"
    script.write_text("\n".join(lines), encoding="utf-8-sig")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                   check=True, capture_output=True)
    shutil.copyfile(TMP / DST, OUT / DST)
    print("wrote", OUT / DST)


if __name__ == "__main__":
    main()

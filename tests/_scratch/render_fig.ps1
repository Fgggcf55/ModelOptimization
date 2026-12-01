param([string]$Json, [string]$Out)

# Plain-ASCII renderer: every string it draws comes from the JSON (UTF-8),
# so no non-ASCII ever lives in this file.
Add-Type -AssemblyName System.Drawing

$raw = [System.IO.File]::ReadAllText($Json, [System.Text.Encoding]::UTF8)
$d = $raw | ConvertFrom-Json

function Col([string]$hex) { [System.Drawing.ColorTranslator]::FromHtml($hex) }
function MakeFont([double]$size, $bold) {
    $st = [System.Drawing.FontStyle]::Regular
    if ($bold -eq $true -or $bold -eq 1) { $st = [System.Drawing.FontStyle]::Bold }
    return New-Object System.Drawing.Font("Microsoft YaHei", [single]$size, $st, [System.Drawing.GraphicsUnit]::Pixel)
}

$W = [int]$d.width
$H = [int]$d.height
$bmp = New-Object System.Drawing.Bitmap($W, $H)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
$g.Clear((Col $d.bg))

foreach ($t in $d.texts) {
    $f = MakeFont $t.size $t.bold
    $b = New-Object System.Drawing.SolidBrush((Col $t.color))
    $g.DrawString([string]$t.text, $f, $b, [single]$t.x, [single]$t.y)
    $f.Dispose(); $b.Dispose()
}

foreach ($p in $d.panels) {
    $x = [single]$p.x; $y = [single]$p.y; $w = [single]$p.w; $h = [single]$p.h

    $bg = New-Object System.Drawing.SolidBrush((Col "#F8FAFC"))
    $bd = New-Object System.Drawing.Pen((Col "#E2E8F0"), 1)
    $g.FillRectangle($bg, $x, $y, $w, $h)
    $g.DrawRectangle($bd, [single]$x, [single]$y, [single]$w, [single]$h)
    $bg.Dispose(); $bd.Dispose()

    $f = MakeFont 18 $true
    $b = New-Object System.Drawing.SolidBrush((Col "#0F172A"))
    $g.DrawString([string]$p.title, $f, $b, [single]($x + 20), [single]($y + 14))
    $f.Dispose(); $b.Dispose()

    $f = MakeFont 13.5 $false
    $b = New-Object System.Drawing.SolidBrush((Col "#64748B"))
    $g.DrawString([string]$p.note, $f, $b, [single]($x + 20), [single]($y + 42))
    $f.Dispose(); $b.Dispose()

    # plot rectangle, then fit the part's bounding box inside it
    $px0 = $x + 34; $py0 = $y + 78
    $pw = $w - 68; $ph = $h - 78 - 60
    if ($null -ne $p.plotw) { $pw = [single]$p.plotw }
    $bx0 = [double]$p.bbox[0]; $bz0 = [double]$p.bbox[1]
    $bx1 = [double]$p.bbox[2]; $bz1 = [double]$p.bbox[3]
    $sx = $pw / ($bx1 - $bx0); $sy = $ph / ($bz1 - $bz0)
    if ($sx -lt $sy) { $s = $sx } else { $s = $sy }
    $ox = $px0 + ($pw - ($bx1 - $bx0) * $s) / 2
    $oy = $py0 + ($ph - ($bz1 - $bz0) * $s) / 2

    # plate footprint
    $frame = New-Object System.Drawing.Pen((Col "#E2E8F0"), 1)
    $g.DrawRectangle($frame, [single]($ox - 8), [single]($oy - 8),
        [single](($bx1 - $bx0) * $s + 16), [single](($bz1 - $bz0) * $s + 16))
    $frame.Dispose()

    if ($p.clip -eq $true) {
        $clipRect = New-Object System.Drawing.RectangleF([single]$px0, [single]$py0, [single]$pw, [single]$ph)
        $g.SetClip($clipRect)
    }

    foreach ($poly in $p.polys) {
        $n = $poly.pts.Count
        $pts = New-Object 'System.Drawing.PointF[]' $n
        for ($i = 0; $i -lt $n; $i++) {
            $q = $poly.pts[$i]
            $pts[$i] = New-Object System.Drawing.PointF(
                [single]($ox + ([double]$q[0] - $bx0) * $s),
                [single]($oy + ($bz1 - [double]$q[1]) * $s))
        }
        $path = New-Object System.Drawing.Drawing2D.GraphicsPath
        if ($null -ne $poly.fillex -and $poly.fillex -eq "alternate") {
            $path.FillMode = [System.Drawing.Drawing2D.FillMode]::Alternate
        } else {
            $path.FillMode = [System.Drawing.Drawing2D.FillMode]::Winding
        }
        $path.AddPolygon($pts)
        $fb = New-Object System.Drawing.SolidBrush((Col $poly.fill))
        $pen = New-Object System.Drawing.Pen((Col $poly.stroke), [single]$poly.width)
        $pen.LineJoin = [System.Drawing.Drawing2D.LineJoin]::Round
        $g.FillPath($fb, $path)
        $g.DrawPath($pen, $path)
        $fb.Dispose(); $pen.Dispose(); $path.Dispose()
    }

    # vertex markers, drawn after the cells so they sit on top of the edges
    if ($null -ne $p.dots) {
        $brush = New-Object System.Drawing.SolidBrush((Col $p.dotcolor))
        $r = [single]$p.dotsize
        foreach ($dt in $p.dots) {
            $cx = [single]($ox + ([double]$dt[0] - $bx0) * $s)
            $cy = [single]($oy + ($bz1 - [double]$dt[1]) * $s)
            $g.FillEllipse($brush, [single]($cx - $r), [single]($cy - $r), [single](2 * $r), [single](2 * $r))
        }
        $brush.Dispose()
    }

    # dashed cut lines, drawn on top, with a small chip label.
    # A mark is vertical (a value of u) unless it carries dir="y", in which case
    # it is a horizontal cut (a value of v) and its label sits at the right end.
    foreach ($m in $p.marks) {
        $dir = "x"
        if ($null -ne $m.dir) { $dir = [string]$m.dir }
        $pen = New-Object System.Drawing.Pen((Col $m.color), [single]1.6)
        if ($null -eq $m.solid -or $m.solid -ne $true) {
            $pen.DashPattern = [single[]]@(5, 4)
        }
        $right = [single]($ox + ($bx1 - $bx0) * $s)
        $top = [single]$oy
        $bot = [single]($oy + ($bz1 - $bz0) * $s)
        if ($dir -eq "y") {
            $yp = [single]($oy + ($bz1 - [double]$m.at) * $s)
            $g.DrawLine($pen, [single]($ox - 6), $yp, [single]($right + 6), $yp)
        } else {
            $xp = [single]($ox + ([double]$m.at - $bx0) * $s)
            $g.DrawLine($pen, $xp, [single]($top - 6), $xp, [single]($bot + 6))
        }
        $pen.Dispose()

        $f = MakeFont 12.5 $true
        $b = New-Object System.Drawing.SolidBrush((Col $m.color))
        $sz = $g.MeasureString([string]$m.label, $f)
        $tw = [single]$sz.Width; $th = [single]$sz.Height
        $dy = 0.0
        if ($null -ne $m.dy) { $dy = [double]$m.dy }
        if ($dir -eq "y") {
            $cx = [single]($right + 12)
            $cy = [single]($yp - $th / 2 + $dy)
        } else {
            $cx = [single]($xp - $tw / 2)
            $cy = [single]($bot + 10 + $dy)
        }
        $chip = New-Object System.Drawing.SolidBrush((Col "#FFFFFF"))
        $g.FillRectangle($chip, [single]($cx - 4), [single]($cy - 1), [single]($tw + 8), [single]($th - 2))
        $g.DrawString([string]$m.label, $f, $b, $cx, $cy)
        $chip.Dispose(); $f.Dispose(); $b.Dispose()
    }

    # Finite cut segments.  A mark runs the whole plate; a real cut does not --
    # a vertical may stop at a row and a row may stop at a vertical -- so the
    # cut set has to be drawable as pieces with both ends given.
    if ($null -ne $p.segs) {
        foreach ($sg in $p.segs) {
            $w = 2.0
            if ($null -ne $sg.width) { $w = [single]$sg.width }
            $pen = New-Object System.Drawing.Pen((Col $sg.color), $w)
            $pen.StartCap = [System.Drawing.Drawing2D.LineCap]::Round
            $pen.EndCap = [System.Drawing.Drawing2D.LineCap]::Round
            if ($null -ne $sg.dash -and $sg.dash -eq $true) {
                $pen.DashPattern = [single[]]@(4, 3)
            }
            if ([string]$sg.ax -eq "v") {
                $xp = [single]($ox + ([double]$sg.at - $bx0) * $s)
                $y0 = [single]($oy + ($bz1 - [double]$sg.from) * $s)
                $y1 = [single]($oy + ($bz1 - [double]$sg.to) * $s)
                $g.DrawLine($pen, $xp, $y0, $xp, $y1)
            } else {
                $yp = [single]($oy + ($bz1 - [double]$sg.at) * $s)
                $x0 = [single]($ox + ([double]$sg.from - $bx0) * $s)
                $x1 = [single]($ox + ([double]$sg.to - $bx0) * $s)
                $g.DrawLine($pen, $x0, $yp, $x1, $yp)
            }
            $pen.Dispose()
        }
    }

    # A short label pinned to a point, for tagging one segment without a chip.
    if ($null -ne $p.tags) {
        foreach ($tg in $p.tags) {
            $f = MakeFont 12 $true
            $b = New-Object System.Drawing.SolidBrush((Col $tg.color))
            $tx = [single]($ox + ([double]$tg.at[0] - $bx0) * $s)
            $ty = [single]($oy + ($bz1 - [double]$tg.at[1]) * $s)
            $g.DrawString([string]$tg.text, $f, $b, $tx, $ty)
            $f.Dispose(); $b.Dispose()
        }
    }

    if ($p.clip -eq $true) { $g.ResetClip() }

    $f = MakeFont 12.5 $false
    $b = New-Object System.Drawing.SolidBrush((Col "#64748B"))
    $g.DrawString([string]$p.foot, $f, $b, [single]($x + 20), [single]($y + $h - 28))
    $f.Dispose(); $b.Dispose()
}

$c = $d.card
$cx = [single]$c.x; $cy = [single]$c.y; $cw = [single]$c.w; $ch = [single]$c.h
$bg = New-Object System.Drawing.SolidBrush((Col "#FFFFFF"))
$bd = New-Object System.Drawing.Pen((Col "#E2E8F0"), 1)
$g.FillRectangle($bg, $cx, $cy, $cw, $ch)
$g.DrawRectangle($bd, [single]$cx, [single]$cy, [single]$cw, [single]$ch)
$bg.Dispose(); $bd.Dispose()

$f = MakeFont 18 $true
$b = New-Object System.Drawing.SolidBrush((Col "#0F172A"))
$g.DrawString([string]$c.title, $f, $b, [single]($cx + 24), [single]($cy + 16))
$f.Dispose(); $b.Dispose()

$yy = $cy + 50
foreach ($ln in $c.lines) {
    $ind = 0
    if ($null -ne $ln.indent) { $ind = [double]$ln.indent }
    if ($null -ne $ln.gap) { $yy = $yy + [double]$ln.gap }
    $f = MakeFont $ln.size $ln.bold
    $b = New-Object System.Drawing.SolidBrush((Col $ln.color))
    if ([string]$ln.text -ne "") {
        $g.DrawString([string]$ln.text, $f, $b, [single]($cx + 24 + $ind), $yy)
    }
    $yy = $yy + $f.GetHeight($g) + 2
    $f.Dispose(); $b.Dispose()
}

$dir = Split-Path -Parent $Out
if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose()
$bmp.Dispose()
Write-Output ("saved " + $Out)

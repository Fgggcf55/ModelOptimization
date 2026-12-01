param([string]$Json)

# Letters an existing PNG in place. All strings come from the JSON (UTF-8), so
# this file stays plain ASCII.
Add-Type -AssemblyName System.Drawing

$d = [System.IO.File]::ReadAllText($Json, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
$src = [System.Drawing.Image]::FromFile($d.png)
$bmp = New-Object System.Drawing.Bitmap($src.Width, $src.Height)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.DrawImage($src, 0, 0)
$src.Dispose()
$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias

foreach ($t in $d.texts) {
    $style = [System.Drawing.FontStyle]::Regular
    if ($t.bold -eq $true) { $style = [System.Drawing.FontStyle]::Bold }
    $font = New-Object System.Drawing.Font("Microsoft YaHei", [single]$t.size, $style, [System.Drawing.GraphicsUnit]::Pixel)
    $brush = New-Object System.Drawing.SolidBrush([System.Drawing.ColorTranslator]::FromHtml($t.color))
    $g.DrawString([string]$t.text, $font, $brush, [single]$t.x, [single]$t.y)
    $font.Dispose(); $brush.Dispose()
}

if ($d.hairlines) {
    foreach ($h in $d.hairlines) {
        $pen = New-Object System.Drawing.Pen([System.Drawing.ColorTranslator]::FromHtml($h.color), [single]$h.w)
        $g.DrawLine($pen, [single]$h.x0, [single]$h.y0, [single]$h.x1, [single]$h.y1)
        $pen.Dispose()
    }
}

$g.Dispose()
$bmp.Save($d.png, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Output "ok"

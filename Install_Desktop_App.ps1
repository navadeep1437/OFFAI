$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$IcoPath = Join-Path $RootDir "FRONTEND\assets\offai-icon.ico"
$VbsPath = Join-Path $RootDir "OFFAI-Launcher.vbs"

# Generate a clean 64x64 .ico file locally using System.Drawing
Add-Type -AssemblyName System.Drawing
$bmp = New-Object System.Drawing.Bitmap 64, 64
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.Clear([System.Drawing.Color]::Transparent)

$bgBrush = New-Object System.Drawing.Drawing2D.LinearGradientBrush(
    (New-Object System.Drawing.Point 0, 0),
    (New-Object System.Drawing.Point 64, 64),
    ([System.Drawing.Color]::FromArgb(255, 15, 23, 42)),
    ([System.Drawing.Color]::FromArgb(255, 30, 41, 59))
)
$g.FillEllipse($bgBrush, 2, 2, 60, 60)

$ringPen = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(255, 56, 189, 248)), 4
$g.DrawEllipse($ringPen, 8, 8, 48, 48)

$coreBrush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 99, 102, 241))
$g.FillEllipse($coreBrush, 21, 21, 22, 22)

$dotBrush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 56, 189, 248))
$g.FillEllipse($dotBrush, 27, 27, 10, 10)

$hIcon = $bmp.GetHicon()
$icon = [System.Drawing.Icon]::FromHandle($hIcon)
$fs = [System.IO.FileStream]::new($IcoPath, [System.IO.FileMode]::Create)
$icon.Save($fs)
$fs.Close()
$g.Dispose(); $bmp.Dispose()

# Create Start Menu & Desktop Shortcuts
$WshShell = New-Object -ComObject WScript.Shell
$StartMenuDir = [Environment]::GetFolderPath("Programs")
$DesktopDir = [Environment]::GetFolderPath("Desktop")

foreach ($dir in @($StartMenuDir, $DesktopDir)) {
    $lnkPath = Join-Path $dir "OFFAI.lnk"
    $sc = $WshShell.CreateShortcut($lnkPath)
    $sc.TargetPath = "wscript.exe"
    $sc.Arguments = "`"$VbsPath`""
    $sc.WorkingDirectory = $RootDir
    $sc.IconLocation = $IcoPath
    $sc.Description = "OFFAI - 100% Offline Local AI Studio"
    $sc.Save()
    Write-Output "Created shortcut: $lnkPath"
}

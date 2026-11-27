# Removes the old Transkrip 1.x cleanly, after Rangnge has replaced it.
#
# What it finds and removes (after asking):
#   - the Transkrip desktop shortcut
#   - the folder Transkrip was built in (with BUILD.bat, .venv, build, dist), found through
#     the shortcut - this is the 700 MB+ program folder
#   - %LOCALAPPDATA%\Transkrip (log, self-test file); downloaded speech models are MOVED to
#     Rangnge first, so Rangnge does not download 1.6 GB again
#   - Transkrip's settings in the registry (HKCU\Software\Transkrip)
# What it never touches: your recordings, transcripts, and the hidden .transkrip folders inside
# your recording folders (Rangnge already copied their glossary, vocabulary and speakers).
# Folders go to the Recycle Bin, so a mistake can be undone.
$ErrorActionPreference = "Continue"
Add-Type -AssemblyName Microsoft.VisualBasic
Add-Type -AssemblyName System.Windows.Forms

function Recycle($path) {
    if (-not (Test-Path $path)) { return }
    try {
        if ((Get-Item $path -Force).PSIsContainer) {
            [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($path, 'OnlyErrorDialogs', 'SendToRecycleBin')
        } else {
            [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($path, 'OnlyErrorDialogs', 'SendToRecycleBin')
        }
        Write-Host "  removed  $path"
    } catch { Write-Host "  could not remove $path : $_" -ForegroundColor Yellow }
}

$found = @()
$lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Transkrip.lnk"
$buildDirs = @()
if (Test-Path $lnk) {
    $target = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk).TargetPath
    $found += "Desktop shortcut: $lnk"
    if ($target -and (Test-Path $target)) {
        $distApp = Split-Path -Parent $target            # ...\dist\Transkrip
        $root = Split-Path -Parent (Split-Path -Parent $distApp)
        if (Test-Path (Join-Path $root "BUILD.bat")) { $buildDirs += $root } else { $buildDirs += $distApp }
    }
}
# Common places in case the shortcut was deleted already
foreach ($c in @("$env:USERPROFILE\Downloads\Transkrip", "$env:USERPROFILE\Desktop\Transkrip",
                 "$env:USERPROFILE\Documents\Transkrip", "C:\00 Paradisaea\05 ART\99 SOFTWARE THROUGH CLAUDE\00 TRANSKRIP\Transkrip")) {
    if ((Test-Path (Join-Path $c "BUILD.bat")) -and ($buildDirs -notcontains $c)) { $buildDirs += $c }
}
foreach ($b in $buildDirs) { $found += "Program/build folder: $b" }
$data = Join-Path $env:LOCALAPPDATA "Transkrip"
if (Test-Path $data) { $found += "App data: $data" }
if (Test-Path "HKCU:\Software\Transkrip") { $found += "Settings: HKCU\Software\Transkrip" }

if ($found.Count -eq 0) {
    [System.Windows.Forms.MessageBox]::Show("No trace of the old Transkrip was found on this laptop.",
        "Remove Transkrip", "OK", "Information") | Out-Null
    exit
}
$list = ($found | ForEach-Object { "  - $_" }) -join "`n"
$q = "Remove the old Transkrip?`n`n$list`n`nDownloaded speech models will be moved to Rangnge first.`nYour recordings and transcripts are not touched. Folders go to the Recycle Bin."
if ([System.Windows.Forms.MessageBox]::Show($q, "Remove Transkrip", "YesNo", "Question") -ne "Yes") { exit }

Get-Process Transkrip -ErrorAction SilentlyContinue | ForEach-Object { $_.Kill(); Start-Sleep -Milliseconds 800 }

# 1. keep the models for Rangnge
$oldModels = Join-Path $data "models"
$newModels = Join-Path $env:LOCALAPPDATA "Rangnge\models"
if (Test-Path $oldModels) {
    foreach ($sub in @("cpu", "openvino")) {
        $s = Join-Path $oldModels $sub
        if (-not (Test-Path $s)) { continue }
        Get-ChildItem $s -Directory | ForEach-Object {
            $d = Join-Path (Join-Path $newModels $sub) $_.Name
            if (-not (Test-Path $d)) {
                New-Item -ItemType Directory -Path (Split-Path -Parent $d) -Force | Out-Null
                Move-Item $_.FullName $d
                Write-Host "  moved model $($_.Name) to Rangnge"
            }
        }
    }
}
# 2. remove the rest
if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Host "  removed  $lnk" }
foreach ($b in $buildDirs) { Recycle $b }
Recycle $data
if (Test-Path "HKCU:\Software\Transkrip") { Remove-Item "HKCU:\Software\Transkrip" -Recurse -Force; Write-Host "  removed  HKCU\Software\Transkrip" }

[System.Windows.Forms.MessageBox]::Show(
    "Transkrip has been removed.`n`nIts speech models now belong to Rangnge. The hidden .transkrip folders in your recording folders were left alone; Rangnge already took their glossary and speakers, so you may delete them whenever you like.",
    "Remove Transkrip", "OK", "Information") | Out-Null

# Removes Rangnge cleanly from this laptop.
#
# Removed: the program, its shortcuts, its entry in Windows Settings > Apps, its settings,
#          its log, saved progress, the downloaded speech models (unless you keep them) and
#          any API key you saved in Windows Credential Manager.
# Kept:    your recordings, transcripts (*.transcript.md), *.rangnge.json files and the
#          rangnge-project.json / rangnge-voices.json files in your folders. They are your
#          research data; delete them yourself if you really want to.
# Folders go to the Recycle Bin, so a mistake can be undone.
$ErrorActionPreference = "Continue"
Add-Type -AssemblyName Microsoft.VisualBasic
Add-Type -AssemblyName System.Windows.Forms

# Run from a temporary copy, so the program folder itself can be removed.
$self = $MyInvocation.MyCommand.Path
if ($self -notlike "$env:TEMP*") {
    $tmp = Join-Path $env:TEMP "Uninstall-Rangnge.ps1"
    Copy-Item $self $tmp -Force
    Start-Process powershell.exe -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$tmp`" -From `"$(Split-Path -Parent $self)`""
    exit
}
$from = $null
for ($i = 0; $i -lt $args.Count; $i++) { if ($args[$i] -eq "-From") { $from = $args[$i + 1] } }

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

$install = Join-Path $env:LOCALAPPDATA "Programs\Rangnge"
if ($from -and (Test-Path (Join-Path $from "Rangnge.exe"))) { $install = $from }
$data = Join-Path $env:LOCALAPPDATA "Rangnge"
$models = Join-Path $data "models"
$modelsGB = 0
if (Test-Path $models) { $modelsGB = [math]::Round(((Get-ChildItem $models -Recurse -File | Measure-Object Length -Sum).Sum / 1GB), 1) }

$msg = "Remove Rangnge from this laptop?`n`nYour recordings and transcripts stay where they are.`nRemoved folders go to the Recycle Bin."
if ([System.Windows.Forms.MessageBox]::Show($msg, "Uninstall Rangnge", "YesNo", "Question") -ne "Yes") { exit }
$keepModels = $false
if ($modelsGB -gt 0) {
    $keepModels = [System.Windows.Forms.MessageBox]::Show(
        "Keep the downloaded speech models ($modelsGB GB)?`n`nChoose Yes if you plan to reinstall Rangnge soon, so nothing has to be downloaded again.",
        "Uninstall Rangnge", "YesNo", "Question") -eq "Yes"
}

Write-Host "Removing Rangnge ..."
Get-Process Rangnge -ErrorAction SilentlyContinue | ForEach-Object { $_.Kill(); Start-Sleep -Milliseconds 800 }

foreach ($lnk in @((Join-Path ([Environment]::GetFolderPath("Desktop")) "Rangnge.lnk"),
                   (Join-Path ([Environment]::GetFolderPath("Programs")) "Rangnge.lnk"))) {
    if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Host "  removed  $lnk" }
}
Recycle $install
if (Test-Path $data) {
    if ($keepModels) {
        Get-ChildItem $data -Force | Where-Object { $_.Name -ne "models" } | ForEach-Object { Recycle $_.FullName }
        Write-Host "  kept     $models"
    } else { Recycle $data }
}
foreach ($k in @("HKCU:\Software\Rangnge", "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Rangnge")) {
    if (Test-Path $k) { Remove-Item $k -Recurse -Force; Write-Host "  removed  $k" }
}
# API keys saved with "Save key" (Windows Credential Manager, target names containing Rangnge)
cmdkey /list | Select-String -Pattern "Target:\s*(.*Rangnge.*)$" | ForEach-Object {
    $t = $_.Matches[0].Groups[1].Value.Trim()
    cmdkey /delete:"$t" | Out-Null
    Write-Host "  removed  saved key ($t)"
}

[System.Windows.Forms.MessageBox]::Show(
    "Rangnge has been removed.`n`nYour recordings, transcripts and project files were not touched.",
    "Uninstall Rangnge", "OK", "Information") | Out-Null

# Rangnge installer: copies the app to your user folder, adds Start-menu and desktop
# shortcuts, and lists Rangnge in Windows Settings -> Apps so it can be removed cleanly.
# No administrator rights needed; nothing outside your own user account is touched.
param([switch]$Quiet)
$ErrorActionPreference = "Stop"
$src = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:LOCALAPPDATA "Programs\Rangnge"
$exeName = "Rangnge.exe"

if (-not (Test-Path (Join-Path $src $exeName))) {
    Write-Host "Rangnge.exe was not found next to this installer." -ForegroundColor Yellow
    exit 1
}

Get-Process Rangnge -ErrorAction SilentlyContinue | ForEach-Object {
    Write-Host "Closing the running Rangnge first..."
    $_.CloseMainWindow() | Out-Null; Start-Sleep -Seconds 2
    if (-not $_.HasExited) { $_.Kill() }
}

if ((Resolve-Path $src).Path.TrimEnd('\') -ne $dest.TrimEnd('\')) {
    Write-Host "Copying Rangnge to $dest ..."
    if (Test-Path $dest) {
        # replace the old program files (your recordings and settings live elsewhere)
        Get-ChildItem $dest -Force | Remove-Item -Recurse -Force
    } else {
        New-Item -ItemType Directory -Path $dest | Out-Null
    }
    Copy-Item -Path (Join-Path $src "*") -Destination $dest -Recurse -Force
}
$exe = Join-Path $dest $exeName

$shell = New-Object -ComObject WScript.Shell
$places = @(
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "Rangnge.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Programs")) "Rangnge.lnk")
)
foreach ($lnk in $places) {
    $s = $shell.CreateShortcut($lnk)
    $s.TargetPath = $exe
    $s.WorkingDirectory = $dest
    $s.IconLocation = "$exe,0"
    $s.Description = "Rangnge - transcription with speakers (rangnge: 'to hear' in Laboya)"
    $s.Save()
}

$version = "2.0"
$verFile = Join-Path $dest "VERSION.txt"
if (Test-Path $verFile) { $version = (Get-Content $verFile -Raw).Trim() }
$key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Rangnge"
New-Item -Path $key -Force | Out-Null
$size = [int]((Get-ChildItem $dest -Recurse -File | Measure-Object Length -Sum).Sum / 1KB)
$props = @{
    DisplayName = "Rangnge"; DisplayVersion = $version; Publisher = "Reza Arlianda (Ejak) with Claude";
    DisplayIcon = "$exe,0"; InstallLocation = $dest; EstimatedSize = $size; NoModify = 1; NoRepair = 1;
    UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$dest\Uninstall-Rangnge.ps1`"";
    URLInfoAbout = "https://github.com/sambeltempoyak/rangnge"
}
foreach ($k in $props.Keys) {
    $type = if ($props[$k] -is [int]) { "DWord" } else { "String" }
    New-ItemProperty -Path $key -Name $k -Value $props[$k] -PropertyType $type -Force | Out-Null
}

Write-Host ""
Write-Host "Rangnge $version is installed." -ForegroundColor Green
Write-Host "  Program:   $dest"
Write-Host "  Shortcuts: desktop and Start menu"
Write-Host "  Remove it: Windows Settings > Apps > Rangnge > Uninstall"

$old = Join-Path $env:LOCALAPPDATA "Transkrip"
$oldLnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Transkrip.lnk"
if ((Test-Path $old) -or (Test-Path $oldLnk)) {
    Write-Host ""
    Write-Host "The old Transkrip is still on this laptop. Rangnge will reuse its downloaded models." -ForegroundColor Yellow
    Write-Host "To remove Transkrip, run 'Uninstall old Transkrip.bat' (in the same download)."
}
if (-not $Quiet) {
    Write-Host ""
    $a = Read-Host "Open Rangnge now? (Y/n)"
    if ($a -ne "n") { Start-Process $exe }
}

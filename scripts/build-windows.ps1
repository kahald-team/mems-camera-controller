[CmdletBinding()]
param([switch]$DebugBuild)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
    if (Test-Path .tools/cargo/bin/cargo.exe) {
        $env:CARGO_HOME = Join-Path $repo '.tools/cargo'
        $env:RUSTUP_HOME = Join-Path $repo '.tools/rustup'
        $env:PATH = "$repo/.tools/cargo/bin;$repo/.tools/mingw64/bin;" + $env:PATH
    }
    & npm.cmd --prefix web_app/frontend run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed' }
    $arguments = @('build', '--locked', '--manifest-path', 'src-tauri/Cargo.toml', '--features', 'custom-protocol')
    if (-not $DebugBuild) { $arguments += '--release' }
    & cargo @arguments
    if ($LASTEXITCODE -ne 0) { throw 'Rust build failed' }
    $profile = if ($DebugBuild) { 'debug' } else { 'release' }
    $exe = Join-Path $repo "src-tauri/target/$profile/mems-camera-controller.exe"
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $repo 'MEMS Camera Controller.lnk'))
    $shortcut.TargetPath = $exe
    $shortcut.WorkingDirectory = $repo
    $shortcut.Description = 'MEMS Camera Controller - Kahald Team'
    $shortcut.IconLocation = "$repo/src-tauri/icons/icon.ico,0"
    $shortcut.Save()
    Write-Host "Built: $exe"
} finally { Pop-Location }

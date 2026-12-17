$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$exe = Join-Path $repo 'src-tauri/target/release/mems-camera-controller.exe'
if (-not (Test-Path $exe)) { throw 'Build the desktop application first: scripts/build-windows.ps1' }
Start-Process -FilePath $exe -WorkingDirectory $repo -WindowStyle Hidden

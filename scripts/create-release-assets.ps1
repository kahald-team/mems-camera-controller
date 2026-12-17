[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
    $version = (Get-Content src-tauri/tauri.conf.json -Raw | ConvertFrom-Json).version
    $output = Join-Path $repo 'dist/release'
    New-Item -ItemType Directory -Path $output -Force | Out-Null
    $setup = "MEMS-Camera-Controller-$version-x64-online-setup.exe"
    Copy-Item -LiteralPath (Join-Path $repo "dist/$setup") -Destination $output
    Copy-Item -LiteralPath (Join-Path $repo "dist/$setup.sha256") -Destination $output
    @"
# MEMS Camera Controller $version

- Windows x64 desktop application with an English interface.
- Online setup downloads private Python, Python libraries and missing Microsoft runtimes.
- USB3 camera runtime/driver included; the MVS client is not required.
- This edition has no object detection, neural network or tracking.

The release workflow builds from the tagged source, runs tests and verifies
the packaged worker before publishing these files.
Clean-Windows installation and real camera/stage operation still require hardware validation.

Maintainer: Kahald Team (kahald@gmail.com)
"@ | Set-Content -LiteralPath (Join-Path $output 'RELEASE_NOTES.md') -Encoding utf8
} finally { Pop-Location }

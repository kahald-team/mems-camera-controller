[CmdletBinding()]
param([string]$Python)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (-not $Python) {
    if (Test-Path -LiteralPath (Join-Path $repo '.venv/Scripts/python.exe')) {
        $Python = Join-Path $repo '.venv/Scripts/python.exe'
    } else {
    $candidates = @(Get-ChildItem "$env:LOCALAPPDATA/MIRIA/*/python-venv/Scripts/python.exe" -ErrorAction SilentlyContinue)
    if ($candidates.Count -ne 1) { throw 'Pass -Python with the path to the MEMS Camera Controller Python environment.' }
    $Python = $candidates[0].FullName
    }
}
$Python = (Resolve-Path -LiteralPath $Python).Path
'import fastapi, uvicorn, serial, cv2, numpy' | & $Python -
if ($LASTEXITCODE -ne 0) { throw 'Python dependencies are incomplete; install backend/requirements.txt in a dedicated environment.' }
$json = @{ python=$Python } | ConvertTo-Json
[System.IO.File]::WriteAllText((Join-Path $repo 'runtime.local.json'), $json, (New-Object System.Text.UTF8Encoding($false)))
Write-Host 'Runtime configured. Launch the compiled MEMS Camera Controller executable. No installs occur at app startup.'

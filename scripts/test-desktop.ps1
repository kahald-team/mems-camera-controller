$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$config = Get-Content (Join-Path $repo 'runtime.local.json') -Raw | ConvertFrom-Json
$env:PYTHONPATH = "$repo/web_app/backend;$repo/desktop"
$env:PYTHONUTF8 = '1'
Push-Location $repo
try {
    & $config.python -m unittest discover -s desktop -p 'test_*.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'Desktop tests failed' }
    & $config.python scripts/smoke-desktop.py
    if ($LASTEXITCODE -ne 0) { throw 'Worker smoke test failed' }
} finally { Pop-Location }

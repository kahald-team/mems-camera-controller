[CmdletBinding()]
param([string]$Payload, [switch]$Assemble, [string]$NsisCompiler, [string]$SevenZipDirectory)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
    $config = Get-Content runtime.local.json -Raw | ConvertFrom-Json
    if (-not $NsisCompiler) { $NsisCompiler = Join-Path $repo '.tools/nsis/nsis-3.08/makensis.exe' }
    if (-not $SevenZipDirectory) { $SevenZipDirectory = Join-Path $repo '.tools/7zip' }
    $NsisCompiler = (Resolve-Path -LiteralPath $NsisCompiler).Path
    $SevenZipDirectory = (Resolve-Path -LiteralPath $SevenZipDirectory).Path
    $env:MIRIA_7ZIP_LICENSE = Join-Path $SevenZipDirectory 'License.txt'
    if ($Assemble) {
        & $config.python scripts/package-online.py
        if ($LASTEXITCODE -ne 0) { throw 'Payload assembly failed' }
    }
    if (-not $Payload) { $Payload = (Get-Content .tools/last-online-package.txt -Raw).Trim() }
    $Payload = (Resolve-Path -LiteralPath $Payload).Path
    if (Test-Path -LiteralPath (Join-Path $Payload 'python')) { throw 'Online payload must not include Python. Create a fresh payload with package-online.py.' }
    foreach ($required in @('installer-online/sources.json','installer-online/runtime-wheels.json','camera/runtime/MvCameraControl.dll','camera/driver/mvu3v.inf','payload-sha256.json','miria-package-id.txt')) {
        if (-not (Test-Path -LiteralPath (Join-Path $Payload $required))) { throw "Incomplete online payload: $required" }
    }
    $driverSignature = Get-AuthenticodeSignature -LiteralPath (Join-Path $Payload 'camera/driver/mvu3v.cat')
    if ($driverSignature.Status -ne 'Valid') { throw 'Invalid camera driver catalog signature' }
    $compiler = $NsisCompiler
    $version = (Get-Content src-tauri/tauri.conf.json -Raw | ConvertFrom-Json).version
    $output = Join-Path $repo "dist/MEMS-Camera-Controller-$version-x64-online-setup.exe"
    $extractor = $SevenZipDirectory
    $manifestHash = (Get-FileHash -LiteralPath (Join-Path $Payload 'payload-sha256.json') -Algorithm SHA256).Hash.Substring(0,16)
    $archive = Join-Path (Split-Path $Payload) "payload-$manifestHash.7z"
    if (-not (Test-Path -LiteralPath $archive)) {
        & (Join-Path $extractor '7z.exe') a -t7z -mx3 -mmt2 -md32m $archive "$Payload\*"
        if ($LASTEXITCODE -ne 0) { throw 'Payload compression failed' }
    }
    & (Join-Path $extractor '7z.exe') t $archive
    if ($LASTEXITCODE -ne 0) { throw 'Payload archive integrity check failed' }
    & $compiler /V3 "/DAPP_VERSION=$version" "/DPAYLOAD=$Payload" "/DOUTPUT=$output" "/DARCHIVE=$archive" "/DEXTRACTOR=$extractor" installer/miria.nsi
    if ($LASTEXITCODE -ne 0) { throw 'Installer compilation failed' }
    $hash = (Get-FileHash -LiteralPath $output -Algorithm SHA256).Hash
    "$hash  $([System.IO.Path]::GetFileName($output))" | Set-Content -LiteralPath "$output.sha256" -Encoding ascii
    Write-Host "SHA256: $hash"
    Write-Host "Installer: $output"
} finally { Pop-Location }

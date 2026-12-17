[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$InstallRoot, [switch]$PrivatePythonOnly)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$log = Join-Path $InstallRoot 'online-install.log'
Start-Transcript -Path $log -Append | Out-Null
try {
    $directory = Join-Path $InstallRoot 'installer-online'
    $sources = Get-Content (Join-Path $directory 'sources.json') -Raw | ConvertFrom-Json
    $wheels = Get-Content (Join-Path $directory 'runtime-wheels.json') -Raw | ConvertFrom-Json
    $cache = Join-Path $env:TEMP ('miria-setup-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $cache | Out-Null
    function Download-Verified($Url, $Hash, $Target) {
        if (-not $Url.StartsWith('https://')) { throw 'HTTPS source required' }
        for ($attempt=1; $attempt -le 3; $attempt++) {
            try {
                Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Target
                if ((Get-FileHash -LiteralPath $Target -Algorithm SHA256).Hash -ne $Hash) { throw "Hash mismatch: $Url" }
                return
            } catch { if ($attempt -eq 3) { throw }; Start-Sleep -Seconds 2 }
        }
    }
    $python = Join-Path $InstallRoot 'python/python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        $archive = Join-Path $cache 'python.zip'
        Download-Verified $sources.python.url $sources.python.sha256 $archive
        Expand-Archive -LiteralPath $archive -DestinationPath (Join-Path $InstallRoot 'python') -Force
    }
    @('python311.zip','.','Lib/site-packages','..','import site') | Set-Content -LiteralPath (Join-Path $InstallRoot 'python/python311._pth') -Encoding ascii
    $packages = Join-Path $InstallRoot 'python/Lib/site-packages'
    New-Item -ItemType Directory -Force -Path $packages | Out-Null
    if (-not (Test-Path -LiteralPath (Join-Path $packages 'pip/__main__.py'))) {
        $pip = Join-Path $cache 'pip.whl'
        Download-Verified $wheels.pip.url $wheels.pip.sha256 $pip
        & $python -B -m zipfile -e $pip $packages
        if ($LASTEXITCODE -ne 0) { throw 'Could not initialize private pip' }
    }
    $installedJson = & $python -B (Join-Path $directory 'installed-packages.py')
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect private Python libraries' }
    $installed = $installedJson | ConvertFrom-Json
    $missing = @($wheels.wheels | Where-Object {
        $name = $_.name.ToLower().Replace('_','-')
        -not $installed.$name -or $installed.$name.Split('+')[0] -ne $_.version.Split('+')[0]
    })
    if ($missing.Count) {
        $requirements = Join-Path $cache 'missing-requirements.txt'
        $missing | ForEach-Object { "$($_.name) @ $($_.url) --hash=sha256:$($_.sha256)" } | Set-Content -LiteralPath $requirements -Encoding ascii
        & $python -B -m pip install --disable-pip-version-check --no-cache-dir --no-compile --no-warn-script-location --no-deps --only-binary=:all: --require-hashes -r $requirements
        if ($LASTEXITCODE -ne 0) { throw 'Python library download/installation failed' }
    } else { Write-Output 'Private Python libraries are already installed.' }
    $vc = Get-ItemProperty 'HKLM:/SOFTWARE/Microsoft/VisualStudio/14.0/VC/Runtimes/x64' -ErrorAction SilentlyContinue
    if (-not $PrivatePythonOnly -and (-not $vc -or $vc.Installed -ne 1 -or $vc.Major -lt 14 -or ($vc.Major -eq 14 -and $vc.Minor -lt 44))) {
        $target = Join-Path $cache 'VC_redist.x64.exe'
        Download-Verified $sources.vcredist.url $sources.vcredist.sha256 $target
        $signature = Get-AuthenticodeSignature -LiteralPath $target
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Microsoft Corporation') { throw 'Visual C++ signature verification failed' }
        $process = Start-Process -FilePath $target -ArgumentList '/install','/quiet','/norestart' -Wait -PassThru -WindowStyle Hidden
        if ($process.ExitCode -notin @(0,1638,3010)) { throw "Visual C++ setup failed: $($process.ExitCode)" }
        if ($process.ExitCode -eq 3010) { Set-Content (Join-Path $InstallRoot 'reboot-required') '1' }
    }
    $wv = Get-ItemProperty 'HKLM:/SOFTWARE/WOW6432Node/Microsoft/EdgeUpdate/Clients/{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}' -ErrorAction SilentlyContinue
    if (-not $PrivatePythonOnly -and (-not $wv -or -not $wv.pv -or $wv.pv -eq '0.0.0.0')) {
        $target = Join-Path $cache 'WebView2.exe'
        Download-Verified $sources.webview.url $sources.webview.sha256 $target
        $signature = Get-AuthenticodeSignature -LiteralPath $target
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Microsoft Corporation') { throw 'WebView2 signature verification failed' }
        $process = Start-Process -FilePath $target -ArgumentList '/silent','/install' -Wait -PassThru -WindowStyle Hidden
        if ($process.ExitCode -notin @(0,1641,3010)) { throw "WebView2 setup failed: $($process.ExitCode)" }
        if ($process.ExitCode -in @(1641,3010)) { Set-Content (Join-Path $InstallRoot 'reboot-required') '1' }
    }
    & $python -B (Join-Path $InstallRoot 'desktop/preflight.py') --report (Join-Path $InstallRoot 'installation-check.json')
    if ($LASTEXITCODE -ne 0) { throw 'Private runtime preflight failed' }
    Set-Content -LiteralPath (Join-Path $InstallRoot 'runtime-ready') '1'
    # Cache only contains downloads created by this invocation. Keep the log in the app folder.
    $resolvedCache = [IO.Path]::GetFullPath($cache)
    $tempRoot = [IO.Path]::GetFullPath($env:TEMP).TrimEnd('\') + '\'
    if ($resolvedCache.StartsWith($tempRoot,[StringComparison]::OrdinalIgnoreCase) -and (Split-Path $resolvedCache -Leaf).StartsWith('miria-setup-')) {
        Remove-Item -LiteralPath $resolvedCache -Recurse -Force
    }
} catch {
    Write-Error $_ -ErrorAction Continue
    exit 1
} finally { Stop-Transcript | Out-Null }

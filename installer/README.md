# Online Windows installer

Output: `dist/MEMS-Camera-Controller-1.0.1-x64-online-setup.exe`.
The installer targets Windows 10/11 Intel/AMD x64 and requires Internet access
and administrator rights. The product name is **MEMS Camera Controller**.
It installs next to the original edition, with its own folder and registry keys.

## What setup does

1. Extract the app, private camera SDK and USB3 driver.
2. Install the signed camera driver through native Windows `pnputil`.
3. Download CPython 3.11.9 embeddable into the app directory if missing.
4. Download/install missing Python libraries from `online/runtime-wheels.json`.
5. Download/install VC++ x64 and WebView2 if missing.
6. Check imports and the private SDK before creating shortcuts.

Direct HTTPS URLs and SHA-256 hashes are pinned. Microsoft installers also need
a valid Microsoft signature. Setup does not replace another application's
Python environment.
No downloads or dependency installation occur when opening the installed app.

## Build

GitHub Actions handles releases using `.github/workflows/release.yml`. It obtains
the official MVS archive through `scripts/prepare-camera-sdk.py`, validates the
archive and the exact x64 DLL/driver hashes in `camera-source.json`, and extracts
them as build inputs. It never executes the vendor installers.

Build the app first using the root README. Also provide NSIS 3 and 7-Zip x64
(`7z.exe`, `7z.dll`, `License.txt`) plus official MVS camera files/license.

```powershell
$env:MIRIA_MVS_SOURCE = 'C:/Program Files (x86)/Common Files/MVS'
$env:MIRIA_MVS_LICENSE = 'C:/path/to/official/LicenseEng.rtf'
./scripts/build-installer.ps1 -Assemble -NsisCompiler 'C:/Program Files (x86)/NSIS/makensis.exe' -SevenZipDirectory 'C:/Program Files/7-Zip'
```

On the current development checkout, optional portable-tool defaults are
`.tools/nsis/nsis-3.08/makensis.exe`, `.tools/7zip` and
`.tools/mvs-licenses/LicenseEng.rtf`. These files are local build inputs, not Git
content.

`-Assemble` creates a new `dist/online-*/app` payload. The builder rejects Python
environments in the payload, verifies the driver
catalog, tests the compressed archive and writes an installer SHA-256 sidecar.
Do not reuse a test payload after installing Python into it.

`prepare-online-runtime.py` resolves the checked-in dependency snapshot against
official wheel indexes on CPython 3.11 Windows x64. It is a maintainer tool that
needs the `packaging` library and does not run on the user's computer.

## Diagnostics and uninstall

Failures leave `online-install.log` and an uninstall entry. Check the log and
rerun setup; matching libraries are skipped. The runtime report is
`installation-check.json`. Camera driver details are in Windows `setupapi.dev.log`.
Restart Windows if setup requests it.

Uninstall removes owned app files and private Python, retaining user experiments, shared camera drivers and WebView2. Close the app
before install/update/uninstall. A package marker guards removal of app folders.

Full setup on clean Windows and camera capture on a new computer remain to be
validated. See [validation](../docs/VALIDATION.md) and
[camera licensing/deployment](../docs/CAMERA_DEPLOYMENT.md). Hikrobot terms must
permit redistribution before an installer containing SDK/driver files is released.

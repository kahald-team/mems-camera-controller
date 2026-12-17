# MEMS Camera Controller

A Windows desktop application for microscope camera capture and three-axis stage
control. Built with **Tauri 2 + React**.
Python runs the camera SDK, image processing and stage communication in a
hidden local worker.

This is a fork of MIRIA Controller 0.1.2 with AI image processing removed: no
YOLO detection, no CNN focus estimation and no model loading. It also has no
object or motion tracking. It has its own application
identifier, data folder and install location, so both editions can be installed
on the same computer. Only one of them can use the camera and the stage COM port
at a time.

**Maintained by Kahald Team · kahald@gmail.com**

## Features

- Manual XYZ motion, homing, saved positions, joystick status and serial monitor.
- Live camera, PNG snapshots, MP4 video recording and Z-stack capture.
- Selectable resolution for everything that is saved (see below).
- Snapshot on the camera toolbar; Z-stack and script capture beside the stage
  controls, available once every axis is homed.
- Notifications for captures, recordings and errors, with the saved path and a
  button that opens its folder. The serial log only shows stage traffic.
- One Settings page for connection, axes, commands and the serial log.
- Opens maximized, leaving the Windows taskbar available.
- A unified window title bar, native Windows file dialogs and local experiment data.

The interface opens immediately. Python starts after the first rendered frame.
The app uses a private loopback session and does not serve its interface over the LAN.

This repository contains the desktop application. Firmware, experiment
archives, SDK binaries and generated installers are excluded. The controller still requires compatible firmware on the device.

## Script capture

A script moves the stage and saves images without further input. Write one
command per line; an arrow marks the line being executed:

```text
MOVE X 10
CAPTURE
MOVE Y 20
CAPTURE
```

`MOVE`, `MOVETO`, `RUN`, `HOME`, `SPEED` and `ACCEL` are the STM32 commands with
the same syntax. `CAPTURE` saves one PNG and `WAIT 2` pauses for two seconds; the
app handles both. Text after `#` is a comment. Scripts can be imported from and
exported to `.txt` files, and the last one is kept after a restart.

The whole script is checked before the stage moves, including the travel range
of every move. A line starts only after the previous motion has reached its
target. Stop, Stop all and Esc end the script and stop the stage.

## Output resolution

The resolution selected on the camera toolbar applies to snapshots, Z-stacks and recordings, and is kept after a restart. The
default is the full sensor size; smaller sizes keep the whole field of view.

| Resolution (2592 × 1944 camera) | Video size per minute at 30 fps |
|---|---|
| 2592 × 1944 (full) | about 1.1 GB |
| 1920 × 1440 | about 620 MB |
| 1296 × 972 | about 280 MB |
| 864 × 648 | about 130 MB |

Snapshots and Z-stacks are lossless PNG. Recordings are MP4 with H.264 from the
encoder built into Windows, or MPEG-4 Part 2 where that encoder is missing. If
the computer cannot keep up, the notification reports how many camera frames were missed;
choose a smaller resolution then. The live view always stays at 864 × 648.

## Install on another Windows computer

No installer of this edition has been published. Build one with the
[installer instructions](installer/README.md), then run it on Windows 10/11
Intel/AMD x64 with Internet access and administrator rights. Setup installs the
included USB3 camera runtime/driver, downloads private Python and the Python
libraries, and adds Visual C++ x64 and WebView2 if they are missing.
See [camera deployment](docs/CAMERA_DEPLOYMENT.md).

## Build from source

Requirements: Windows x64, Python **3.11 x64**, Node.js **20+**, and a Rust
toolchain with a matching Windows linker. The current build was checked using
`stable-x86_64-pc-windows-gnu` and MinGW-w64. The standard MSVC toolchain needs
Visual Studio C++ Build Tools and the Windows SDK. WebView2 is needed to run.
An installed Hikrobot SDK is needed for real camera capture during development.

```powershell
py -3.11 -m venv .venv
./.venv/Scripts/python.exe -m pip install --upgrade pip
./.venv/Scripts/python.exe -m pip install --require-hashes --no-deps -r installer/online/requirements.lock.txt
npm.cmd --prefix web_app/frontend ci
./scripts/setup-runtime.ps1 -Python ./.venv/Scripts/python.exe
./scripts/build-windows.ps1
./run_app.ps1
```

The locked Python dependencies target CPython 3.11 Windows x64.

The output is `src-tauri/target/release/mems-camera-controller.exe`. GNU builds also need
the emitted `WebView2Loader.dll`; MSVC releases link the loader statically.
Development output also creates a `MEMS Camera Controller.lnk`
shortcut. Keep the checkout and `runtime.local.json` available when running a
development build. Use the installer to distribute the app to another computer.

`runtime.local.json`, `.venv`, `.tools`, `dist` and Rust/frontend build output
are ignored by Git.

## Validation

```powershell
./scripts/test-desktop.ps1
./.venv/Scripts/python.exe scripts/run-backend-tests.py
npm.cmd --prefix web_app/frontend test
cargo test --locked --release --manifest-path src-tauri/Cargo.toml --features custom-protocol
```

The desktop checks exercise session authorization, settings import,
private SDK configuration and worker lifecycle. See [validation status](docs/VALIDATION.md)
for results and hardware limitations. Build success does not
replace camera/stage testing on the target computer.

## GitHub Actions releases

The [Windows Release workflow](.github/workflows/release.yml) runs when a version
tag such as `v1.0.0` is pushed, or manually through **Actions → Windows Release**
with an existing tag. The tag must match the app version. Version `0.x` tag builds
are published as preview releases while hardware deployment is being validated.

Actions downloads the pinned official MVS distribution and extracts verified
runtime/driver files without installing MVS on the runner. It installs locked
Python dependencies, runs tests, builds the app/online setup, and checks the
packaged worker. Git contains no SDK binary.

Each successful release contains the online installer and its SHA-256 sidecar.
The release is published only after all assets upload successfully. Only the publishing job has `contents: write`;
no personal access token or camera archive secret is needed by the workflow.

```powershell
git tag v1.0.0
git push origin v1.0.0
```

For future releases, update application, Cargo and frontend package versions
consistently before creating a new tag. Installer names and Windows version
metadata are derived from `src-tauri/tauri.conf.json`.
See [installer details](installer/README.md).

## Data and settings

Data is stored under `%LOCALAPPDATA%/vn.mems.camera-controller`:

| Path | Contents |
|---|---|
| `settings/` | Output resolution, joystick and saved-position settings |
| `recordings/` | Recordings not yet moved to the folder you chose |
| `sessions/<id>/backend.log` | Python worker diagnostics |
| `sessions/<id>/startup.jsonl` | Startup timing events |

The joystick setting of an older MIRIA install is copied once when available.
Settings of the original edition are not shared, so save positions again here. Historical experiments
are not migrated automatically. Uninstall keeps user data; shared camera drivers and WebView2 are also retained.

## Repository layout

```text
desktop/          Python worker entry point and installer readiness check
src-tauri/        Rust app lifecycle, native dialogs and window configuration
web_app/frontend/ React interface
web_app/backend/  Python camera, stage link and tests
installer/        Online NSIS setup and locked prerequisite downloads
scripts/          Build, runtime setup and verification commands
docs/             Camera deployment, protocol and validation
```

## Third-party components

The microscope icon uses Lucide paths; its license is included under
`src-tauri/icons/`. Camera SDK/driver files have separate Hikrobot terms and
are not committed here. Keep upstream notices and confirm redistribution
rights before distributing an installer containing those components.

All rights reserved · Kahald Team

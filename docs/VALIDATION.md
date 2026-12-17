# Validation status

Results for MEMS Camera Controller 1.0.0, checked locally on one Windows 11 x64
development computer. Results of the original MIRIA Controller do not apply here.

## Verified software behavior

- A clean CPython 3.11.9 environment with only the 22 locked wheels runs the
  whole application. No AI library (PyTorch, OpenVINO, Ultralytics) is installed.
- Desktop tests (5), backend tests (80), capture-script parser tests (6) and
  the Rust tests (3) pass.
- TypeScript/Vite production build and Rust/Tauri Windows x64 release build.
- Worker smoke test: health, state, session authorization, CORS and clean shutdown.
- The built application opens maximized without covering the taskbar, both pages
  render without console errors and it closes its Python worker.
- The window buttons stay visible at window widths from 1000 to 1920.
- The online installer builds. Its payload loads the private camera SDK
  (API `0x4080202`) and starts the worker.

## Verified with the real camera

The USB3 camera delivered 2592 × 1944 at about 31 frames per second. The sensor
was dark (no light or lens cap on), so image quality and color were not judged.

- PNG snapshots have the exact size at all four resolutions.
- Eight-second H.264 MP4 recordings at each resolution, with the live view active:
  239-249 frames written and read back, 0 or 1 camera frame missed.
- In the built application, a snapshot and a recording were saved through the
  Windows dialogs at 2592 × 1944 and 1296 × 972.
- The faster color conversion gives the same pixels as the previous code on a
  random raw Bayer image.

Video size was measured on this dark image and follows the encoder's fixed target
of about one bit per pixel. Long recordings were not tested.

## Known intermittent test

`test_records_each_camera_frame_at_camera_rate` depends on wall-clock timing and
can report one dropped frame when the computer is overloaded. It failed in 4 of
60 runs with six suites running in parallel during a release build, measured
before recording and encoding were split into two threads.

## Not yet verified

- Image quality on a lit sample, long recordings, and Z-stack and script
  capture with the stage. Script capture was run with a simulated stage.
- Real stage connection, homing, jog and saved positions. Backlash compensation
  was removed, so commands reach the firmware exactly as entered.
- Running the installer, including on a clean Windows computer.
- The GitHub Actions release workflow of this edition.

Compare camera, homing, movement, stop/fault behavior and Z-stack capture with the
original application on the same hardware before relying on this edition.

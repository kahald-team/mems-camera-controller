# MEMS Camera Controller repository conventions

This is the edition of MIRIA Controller without AI image processing. Do not add
object detection, neural networks, inference runtimes (PyTorch, OpenVINO,
Ultralytics, ONNX) or model files here; that work belongs in the original
`miria-rust` repository. The scope is the camera, the STM32 stage and
capture (snapshot, Z-stack, video). Do not add object or motion tracking,
image-folder analysis or backlash compensation.

Use English for product text and documentation. The product name is exactly
`MEMS Camera Controller`, so this edition is never confused with the original
when both are installed. Keep its separate application identifier
(`vn.mems.camera-controller`), install directory and registry keys.
Keep Python image processing and stage behavior intact unless a task explicitly
changes it. The app is Windows-only and local-only.
Do not commit firmware, SDK binaries, Python environments, installers, generated
build output or experiment data.

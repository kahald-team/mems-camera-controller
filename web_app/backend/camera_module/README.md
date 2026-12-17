# Hikrobot camera module

Thread-safe camera access used by MEMS Camera Controller's Python worker.

- `core/`: camera lifecycle, frame buffering and camera exceptions.
- `config/`: capture configuration.
- `drivers/`: vendor SDK bindings and pixel format declarations.
- `utils/`: image/pixel conversion helpers.
- `legacy.py`: compatibility entry points used by existing capture code.

The desktop runner configures the private SDK DLL path before importing the
backend. Development can use an installed MVS SDK. The client application does
not need to be running. See [camera deployment](../../../docs/CAMERA_DEPLOYMENT.md).

```python
from camera_module import Camera, CameraConfig
```

Keep SDK calling conventions and ownership of frame buffers intact when editing
the bindings. Do not treat SDK enumeration without an attached camera as capture
validation. Vendor SDK binaries, drivers and their separate license are supplied
as build inputs rather than committed here.

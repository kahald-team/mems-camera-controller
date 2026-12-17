"""Run backend tests with the same private camera DLL setup as the desktop worker."""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


def main():
    sys.path.insert(0, str(ROOT/'web_app/backend'))
    handles = []
    source = os.environ.get('MIRIA_MVS_SOURCE')
    configured = os.environ.get('MVS_CAMERA_CONTROL_DLL')
    if source or configured:
        dll = Path(configured) if configured else Path(source)/'Runtime/Win64_x64/MvCameraControl.dll'
        dll = dll.resolve(strict=True)
        os.environ['MVS_CAMERA_CONTROL_DLL'] = str(dll)
        for directory in [dll.parent, *[p for p in dll.parent.rglob('*') if p.is_dir()]]:
            handles.append(os.add_dll_directory(str(directory)))
        # Fail explicitly if the prepared SDK cannot load; do not silently mock it.
        from camera_module.drivers.MvCameraControl_class import MvCamera
        print(f'Private camera SDK: {dll} (API {MvCamera().MV_CC_GetSDKVersion():#x})', flush=True)
    suite = unittest.defaultTestLoader.discover(str(ROOT/'web_app/backend/tests'))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())

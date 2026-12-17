"""Installer readiness check. Does not connect to or move hardware."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    report = {'python': sys.version, 'executable':sys.executable, 'ok':False}
    try:
        sys.path.insert(0, str(ROOT/'desktop'))
        from runner import configure_packaged_camera
        configure_packaged_camera()
        sys.path.insert(0, str(ROOT/'web_app/backend'))
        import fastapi, uvicorn, serial, cv2, numpy
        from camera_module.drivers.MvCameraControl_class import MvCamera, MvCamCtrldll
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetModuleFileNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_ulong]
        filename = ctypes.create_unicode_buffer(32768)
        kernel.GetModuleFileNameW(MvCamCtrldll._handle, filename, len(filename))
        actual = Path(filename.value).resolve()
        if actual != (ROOT/'camera/runtime/MvCameraControl.dll').resolve():
            raise RuntimeError(f'SDK loaded from outside package: {actual}')
        report.update(camera_sdk=str(actual), sdk_version=hex(MvCamera().MV_CC_GetSDKVersion()), ok=True)
    except Exception as exc:
        report['error'] = str(exc)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text, encoding='utf-8')
    print(text)
    return 0 if report['ok'] else 1


if __name__ == '__main__': raise SystemExit(main())

"""Local-only Python worker. The desktop window never waits for this module."""
from __future__ import annotations

import argparse
import ctypes
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
_DLL_DIRECTORIES = []


def configure_packaged_camera(root=ROOT):
    """Use the SDK shipped with the app, without relying on global MVS/PATH."""
    camera = root / "camera" / "runtime"
    dll = camera / "MvCameraControl.dll"
    if dll.is_file():
        os.environ["MVS_CAMERA_CONTROL_DLL"] = str(dll)
        for folder in [camera, *[p for p in camera.rglob("*") if p.is_dir()]]:
            _DLL_DIRECTORIES.append(os.add_dll_directory(str(folder)))
        os.environ["PATH"] = str(camera) + os.pathsep + os.environ.get("PATH", "")


class SessionGateway:
    """Keep all APIs/streams behind an unpredictable per-process URL prefix."""
    def __init__(self, app, token):
        if not token or len(token) < 24:
            raise ValueError("A desktop session token is required")
        self.app, self.prefix = app, "/session/" + token

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        if not path.startswith(self.prefix + "/"):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            else:
                await send({"type": "http.response.start", "status": 403, "headers": []})
                await send({"type": "http.response.body", "body": b"Forbidden"})
            return
        scope = dict(scope)
        scope["path"] = path[len(self.prefix):]
        scope["raw_path"] = scope["path"].encode("utf-8")
        return await self.app(scope, receive, send)


def prepare_data(directory: Path):
    """Import settings once; never write into the original application's profile."""
    directory.mkdir(parents=True, exist_ok=True)
    settings = directory / "settings"
    settings.mkdir(exist_ok=True)
    legacy = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MIRIA"
    marker = settings / "migration-v1.json"
    if not marker.exists():
        copied = []
        for name in ("joystick.json",):
            source, target = legacy / name, settings / name
            if source.is_file() and not target.exists():
                shutil.copy2(source, target)
                copied.append(name)
        marker.write_text(json.dumps({"source": str(legacy), "copied": copied}), encoding="utf-8")
    os.environ["MIRIA_SETTINGS_DIR"] = str(settings)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", type=Path, required=True)
    parser.add_argument("--stop-file", type=Path, required=True)
    parser.add_argument("--parent-pid", type=int, required=True)
    args = parser.parse_args()
    data = Path(os.environ["MIRIA_DESKTOP_DATA"])
    prepare_data(data)
    configure_packaged_camera()
    server_holder = []
    shutting_down = threading.Event()

    def monitor_parent():
        handle = None
        if os.name == "nt":
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
            kernel.OpenProcess.restype = ctypes.c_void_p
            kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            kernel.CloseHandle.argtypes = [ctypes.c_void_p]
            handle = kernel.OpenProcess(0x00100000, False, args.parent_pid)
        try:
            while not shutting_down.wait(.2):
                parent_gone = os.name == "nt" and (not handle or kernel.WaitForSingleObject(handle, 0) == 0)
                if args.stop_file.exists() or parent_gone:
                    if not server_holder:
                        os._exit(0)  # API/hardware have not started yet.
                    if server_holder:
                        server_holder[0].should_exit = True
                    # Also covers imports stuck before the event loop.
                    if not shutting_down.wait(10):
                        os._exit(1)
                    return
        finally:
            if handle:
                kernel.CloseHandle(handle)

    threading.Thread(target=monitor_parent, daemon=True, name="desktop-parent").start()
    sys.path.insert(0, str(ROOT / "web_app/backend"))
    import uvicorn
    from app.main import app
    token = os.environ["MIRIA_DESKTOP_TOKEN"]
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    config = uvicorn.Config(SessionGateway(app, token), host="127.0.0.1", port=port,
                            access_log=False, timeout_graceful_shutdown=3)
    server = uvicorn.Server(config)
    server_holder.append(server)
    args.endpoint.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.endpoint.with_suffix(".tmp")
    temporary.write_text(json.dumps({"base_url": f"http://127.0.0.1:{port}/session/{token}", "pid": os.getpid()}), encoding="utf-8")
    temporary.replace(args.endpoint)
    try:
        server.run(sockets=[sock])
    finally:
        shutting_down.set()
        sock.close()
        args.endpoint.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

"""Exercise the real local worker without opening hardware."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen, Request
from urllib.error import HTTPError, URLError

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as temp:
    data = Path(temp)
    endpoint, stop = data/"endpoint.json", data/"stop"
    env = dict(os.environ, MIRIA_DESKTOP_DATA=str(data), MIRIA_DESKTOP_TOKEN="a"*32, PYTHONUTF8="1")
    started = time.perf_counter()
    with (data/"backend.log").open("w", encoding="utf-8") as log:
        child = subprocess.Popen([sys.executable, str(root/"desktop/runner.py"), "--endpoint", str(endpoint),
                                  "--stop-file", str(stop), "--parent-pid", str(os.getpid())], env=env, stdout=log, stderr=log)
        try:
            while time.perf_counter()-started < 60:
                if child.poll() is not None: raise RuntimeError((data/"backend.log").read_text(encoding="utf-8"))
                if endpoint.exists():
                    url = json.loads(endpoint.read_text())["base_url"]
                    try:
                        with urlopen(url+"/api/health", timeout=1) as response:
                            assert json.load(response)["status"] == "ok"
                        break
                    except URLError: pass
                time.sleep(.1)
            else: raise TimeoutError("Backend did not become ready")
            print(f"API ready in {time.perf_counter()-started:.3f}s")
            origin = url.split('/session/')[0]
            try:
                urlopen(origin+"/api/state", timeout=2)
                raise AssertionError("Unauthenticated API accepted")
            except HTTPError as error: assert error.code == 403
            for path in ["/api/state", "/api/camera/status", "/api/capture/settings"]:
                with urlopen(url+path, timeout=3) as response: assert isinstance(json.load(response), dict)
            request = Request(url+"/api/health", headers={"Origin": "http://tauri.localhost"})
            with urlopen(request) as response: assert response.headers['Access-Control-Allow-Origin'] == 'http://tauri.localhost'
            before = time.perf_counter()
            stop.write_text("stop")
            assert child.wait(timeout=15) == 0
            print(f"Graceful shutdown in {time.perf_counter()-before:.3f}s; API, auth and CORS passed")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()

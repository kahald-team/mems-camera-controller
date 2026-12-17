"""Exercise the assembled application with no system Python or MVS on PATH."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.request import urlopen
from urllib.error import URLError


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('payload', type=Path)
    parser.add_argument('--python', type=Path, help='Use an existing private Python runtime for build-machine checks')
    args = parser.parse_args()
    app = args.payload.resolve()
    with tempfile.TemporaryDirectory(prefix='miria-package-check-') as temp:
        directory = Path(temp)
        env = dict(os.environ)
        for key in ['PYTHONHOME','PYTHONPATH','MVS_CAMERA_CONTROL_DLL','MIRIA_SETTINGS_DIR']:
            env.pop(key, None)
        env.update(PATH=str(Path(os.environ['WINDIR'])/'System32'),
                   LOCALAPPDATA=str(directory), MIRIA_DESKTOP_DATA=str(directory/'data'),
                   MIRIA_DESKTOP_TOKEN='package-smoke-session-token-123456',
                   PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1')
        endpoint, stop = directory/'endpoint.json', directory/'stop'
        started=time.monotonic()
        with (directory/'worker.log').open('w', encoding='utf-8') as log:
            worker=subprocess.Popen([str(args.python.resolve() if args.python else app/'python/python.exe'), '-B', '-u', str(app/'desktop/runner.py'),
                    '--endpoint',str(endpoint),'--stop-file',str(stop),'--parent-pid',str(os.getpid())],
                    cwd=directory, env=env, stdout=log, stderr=log)
            try:
                for _ in range(300):
                    if worker.poll() is not None: raise RuntimeError((directory/'worker.log').read_text(encoding='utf-8'))
                    if endpoint.exists():
                        base=json.loads(endpoint.read_text())['base_url']
                        try:
                            with urlopen(base+'/api/health', timeout=1) as response:
                                assert json.load(response)['status']=='ok'
                            break
                        except URLError: pass
                    time.sleep(.2)
                else: raise TimeoutError('Packaged worker did not become ready')
                print(f'Packaged API ready: {time.monotonic()-started:.3f}s', flush=True)
                for path in ['/api/state','/api/camera/status']:
                    with urlopen(base+path, timeout=30) as response: assert isinstance(json.load(response),dict)
                stop.write_text('stop')
                assert worker.wait(timeout=15)==0
                print('Private Python, bundled SDK, worker and shutdown: passed',flush=True)
            finally:
                if worker.poll() is None: worker.kill();worker.wait()


if __name__=='__main__': main()

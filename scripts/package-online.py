"""Prepare application + camera support only. Python is external."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[1]


if __name__=='__main__':
    target=ROOT/'dist'/('online-'+datetime.now().strftime('%Y%m%d-%H%M%S'))/'app'
    target.mkdir(parents=True)
    for folder in ['app','camera_module']:
        shutil.copytree(ROOT/'web_app/backend'/folder,target/'web_app/backend'/folder,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copytree(ROOT/'desktop',target/'desktop',ignore=shutil.ignore_patterns('__pycache__','*.pyc','test_*.py'))
    camera=Path(os.environ.get('MIRIA_MVS_SOURCE',r'C:\Program Files (x86)\Common Files\MVS'))
    shutil.copytree(camera/'Runtime/Win64_x64',target/'camera/runtime')
    shutil.copytree(camera/'Licenses',target/'camera/licenses')
    (target/'camera/driver').mkdir()
    for name in ['mvu3v.inf','mvu3v.cat','mvu3v.sys','WdfCoInstaller01011.dll']:
        shutil.copy2(camera/'Drivers/Usb3.0'/name,target/'camera/driver'/name)
    license_path=Path(os.environ.get('MIRIA_MVS_LICENSE',str(ROOT/'.tools/mvs-licenses/LicenseEng.rtf')))
    if not license_path.is_file(): raise RuntimeError('Set MIRIA_MVS_LICENSE to the official Hikrobot English license RTF.')
    shutil.copy2(license_path,target/'camera/licenses/Hikrobot-License.rtf')
    shutil.copytree(ROOT/'installer/online',target/'installer-online')
    shutil.copy2(ROOT/'src-tauri/target/release/mems-camera-controller.exe',target)
    # MSVC links the WebView2 loader statically; GNU builds need its DLL.
    loader=ROOT/'src-tauri/target/release/WebView2Loader.dll'
    if loader.is_file(): shutil.copy2(loader,target)
    shutil.copy2(ROOT/'src-tauri/icons/icon.ico',target/'app.ico')
    shutil.copy2(ROOT/'src-tauri/icons/LICENSE-LUCIDE.txt',target/'LICENSE-LUCIDE.txt')
    shutil.copy2(Path(os.environ.get('MIRIA_7ZIP_LICENSE',str(ROOT/'.tools/7zip/License.txt'))),target/'LICENSE-7ZIP.txt')
    (target/'runtime.local.json').write_text(json.dumps({'python':'python/python.exe'},indent=2))
    (target/'miria-package-id.txt').write_text('vn.mems.camera-controller')
    manifest={str(p.relative_to(target)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in target.rglob('*') if p.is_file()}
    (target/'payload-sha256.json').write_text(json.dumps(manifest,indent=2))
    (ROOT/'.tools').mkdir(exist_ok=True)
    (ROOT/'.tools/last-online-package.txt').write_text(str(target))
    print(json.dumps({'payload':str(target),'files':len(manifest),'python_bundled':False}))

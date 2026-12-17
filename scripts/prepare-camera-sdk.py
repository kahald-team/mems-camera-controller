"""Extract pinned official camera build inputs without installing the MVS client."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def one(directory, pattern):
    matches = list(directory.rglob(pattern))
    if len(matches) != 1:
        raise RuntimeError(f'Expected exactly one {pattern} in {directory}, found {len(matches)}')
    return matches[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, help='Use a previously downloaded official archive')
    parser.add_argument('--sevenzip', type=Path, default=Path(r'C:/Program Files/7-Zip/7z.exe'))
    parser.add_argument('--output', type=Path, default=ROOT/'.tools/camera-sdk')
    args = parser.parse_args()
    configuration = json.loads((ROOT/'installer/camera-source.json').read_text())
    output = args.output.resolve()
    if output.exists():
        raise RuntimeError(f'Choose a new output directory to preserve existing files: {output}')
    stage = ROOT/'.tools'/('camera-extract-'+uuid4().hex)
    stage.mkdir(parents=True)
    archive = args.archive.resolve() if args.archive else stage/'MVS.zip'
    if not args.archive:
        request = Request(configuration['url'], headers={
            'User-Agent': 'Mozilla/5.0', 'Referer': configuration['referer']})
        print('Downloading the pinned official MVS archive...', flush=True)
        with urlopen(request, timeout=120) as response, archive.open('wb') as target:
            shutil.copyfileobj(response, target, 1024 * 1024)
    if digest(archive) != configuration['sha256']:
        raise RuntimeError('Official camera archive SHA-256 mismatch')

    def extract(source, destination, *patterns, duplicates=False):
        subprocess.run([str(args.sevenzip.resolve()), 'x', str(source),
                        '-o'+str(destination), '-r', '-y', '-aou' if duplicates else '-aoa',
                        *patterns], check=True, stdout=subprocess.DEVNULL)

    extract(archive, stage/'distribution', '*.exe')
    installer = one(stage/'distribution', '*.exe')
    if digest(installer) != configuration['installer_sha256']:
        raise RuntimeError('Official camera installer SHA-256 mismatch')
    extract(installer, stage/'client', 'Compress.7z', '*LicenseEng.rtf')
    extract(one(stage/'client', 'Compress.7z'), stage/'wrapper', '*Runtime_STD.exe')
    extract(one(stage/'wrapper', '*Runtime_STD.exe'), stage/'inner', 'Compress.7z', 'Licenses/*')
    extract(one(stage/'inner', 'Compress.7z'), stage/'platform', '*x64_Setup.exe')
    extract(one(stage/'platform', '*x64_Setup.exe'), stage/'components',
            'MVS_Runtime_x64_Setup.exe', 'MVS_Driver_Setup.exe')
    extract(one(stage/'components', 'MVS_Runtime_x64_Setup.exe'), stage/'runtime', 'Win64_x64/*')
    runtime = one(stage/'runtime', 'Win64_x64')
    if digest(runtime/'MvCameraControl.dll') != configuration['runtime_dll_sha256']:
        raise RuntimeError('Camera runtime DLL does not match the verified x64 SDK')
    extract(one(stage/'components', 'MVS_Driver_Setup.exe'), stage/'drivers', 'Usb3.0/*', duplicates=True)
    # The vendor NSIS archive repeats basenames for several Windows variants.
    # Select the exact previously verified x64 bytes rather than archive order.
    candidates = [(path, digest(path)) for path in (stage/'drivers').rglob('*') if path.is_file()]
    for name, expected in configuration['usb3_files'].items():
        matches = [path for path, actual in candidates if actual == expected]
        if not matches:
            raise RuntimeError(f'The verified x64 driver file is missing: {name}')
        destination = output/'Drivers/Usb3.0'/name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(matches[0], destination)
    shutil.copytree(runtime, output/'Runtime/Win64_x64')
    shutil.copytree(one(stage/'inner', 'Licenses'), output/'Licenses')
    license_path = output/'Licenses/Hikrobot-License.rtf'
    shutil.copy2(one(stage/'client', 'LicenseEng.rtf'), license_path)
    result = {'MIRIA_MVS_SOURCE': str(output), 'MIRIA_MVS_LICENSE': str(license_path),
              'MVS_CAMERA_CONTROL_DLL': str(output/'Runtime/Win64_x64/MvCameraControl.dll')}
    (ROOT/'.tools/camera-build-config.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    if os.environ.get('GITHUB_ENV'):
        with open(os.environ['GITHUB_ENV'], 'a', encoding='utf-8') as environment:
            for key, value in result.items():
                environment.write(f'{key}={value}\n')
    print(json.dumps(result, indent=2))
    print('Verified camera runtime/driver extracted. No vendor installer was executed.')


if __name__ == '__main__':
    main()

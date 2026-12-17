"""Resolve exact installed versions to public wheels and published SHA-256s."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from urllib.request import urlopen
from packaging.tags import sys_tags
from packaging.utils import parse_wheel_filename

ROOT=Path(__file__).resolve().parents[1]
TAGS={tag:i for i,tag in enumerate(sys_tags())}


def resolve(item):
    name, version=item
    data=json.load(urlopen('https://pypi.org/pypi/'+name+'/'+version+'/json' if version else 'https://pypi.org/pypi/'+name+'/json',timeout=30))
    candidates=[]
    for file in data['urls']:
        if file.get('yanked') or not file['filename'].endswith('.whl'):continue
        _,_,_,tags=parse_wheel_filename(file['filename'])
        ranks=[TAGS[t] for t in tags if t in TAGS]
        if ranks:candidates.append((min(ranks),file))
    if not candidates: raise RuntimeError(f'No public Windows/Python wheel for {name} {version}')
    _,file=min(candidates,key=lambda pair:pair[0])
    return {'name':name,'version':data['info']['version'],'url':file['url'],'sha256':file['digests']['sha256'],'filename':file['filename']}


if __name__=='__main__':
    directory=ROOT/'installer/online'
    snapshot=json.loads((directory/'runtime-wheels.json').read_text())
    versions={item['name']:item['version'] for item in snapshot['wheels']}
    with ThreadPoolExecutor(max_workers=12) as pool:
        wheels=list(pool.map(resolve,versions.items()))
    pip=resolve(('pip',snapshot['pip']['version']))
    directory.mkdir(exist_ok=True)
    (directory/'runtime-wheels.json').write_text(json.dumps({'pip':pip,'wheels':wheels},indent=2))
    (directory/'requirements.lock.txt').write_text('\n'.join(f"{w['name']} @ {w['url']} --hash=sha256:{w['sha256']}" for w in wheels)+'\n')
    print(f'Resolved {len(wheels)} wheels plus pip with public hashes')

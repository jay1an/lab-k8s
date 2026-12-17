"""Exercise the R46 runtime on the selected image without live volumes or credentials."""
import json
from pathlib import Path
import runpy
import secrets
import subprocess

here = Path(__file__).resolve().parent
root = here.parents[2]
platform = root/'deploy/platform/nextcloud'
app = root/'deploy/coder-candidate/r45/thesis/lab_papers'
cluster = runpy.run_path(str(here/'cloud_cluster.py'))
k = cluster['k']


def runtime():
    yield here/'paper_v2_runtime.py', 'paper_v2_runtime.py'
    for f in ['__init__.py', 'archive.py', 'export.py']:
        yield platform/'paper_archive'/f, 'paper_archive/'+f


def apps():
    for folder in [app, platform/'portal_link']:
        for src in sorted(folder.rglob('*')):
            rel = src.relative_to(folder)
            if rel.parts[0] in ('appinfo','lib','templates','css','js','img') and src.suffix in (
                    '.php','.css','.js','.xml','.svg'):
                if src.resolve() != src or not src.is_file():
                    raise RuntimeError('unexpected app source')
                yield src, folder.name+'/'+str(rel)


def probe():
    name = 'paper-r46-'+secrets.token_hex(5)
    pod = cluster['probe'](name)
    pod['metadata']['labels'] = {'app': 'paper-r46-probe'}
    spec = pod['spec']
    spec.pop('hostAliases', None)
    spec['containers'] = spec['containers'][:1]
    spec['volumes'] = [dict(name='scratch',emptyDir={'medium':'Memory','sizeLimit':'64Mi'})]
    role = spec['containers'][0]
    role['volumeMounts'] = [dict(name='scratch',mountPath='/tmp')]
    live = json.loads(k('get','pod/cloud-0','-o','json'))['spec']
    if live['nodeName'] != 'lab-control-02' or role['image'] != next(
            c['image'] for c in live['containers'] if c['name']=='app'):
        raise RuntimeError('live image or node changed')
    k('create','-f','-',stdin=json.dumps(pod))
    try:
        k('wait','--for=condition=Ready','pod/'+name,'--timeout=60s')
        import io, tarfile
        body = io.BytesIO()
        with tarfile.open(fileobj=body,mode='w') as tar:
            for source, path in [*runtime(), *apps()]:
                tar.add(source,arcname=path,recursive=False)
        subprocess.run(['kubectl','-n','lab-cloud','exec','-i',name,'-c','check','--','tar',
                        '-xf','-','-C','/tmp'],input=body.getvalue(),check=True,timeout=40)
        print(k('exec',name,'-c','check','--','sh','-ec',
                'cd /tmp; test "$(id -u)" = 99; for f in $(find . -name "*.php"); do php -l "$f"; done; '
                'php -r \'exit(class_exists("ZipArchive") && function_exists("exec") ? 0 : 1);\'; '
                '/usr/bin/python3 -IB paper_v2_runtime.py trial'))
    finally:
        k('delete','pod',name,'--timeout=45s')


if __name__ == '__main__':
    probe()

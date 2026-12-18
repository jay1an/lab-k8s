"""R47 static assets only. Retain R46 app and portal assets for rollback."""
import base64
import copy
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import time

here = Path(__file__).resolve().parent
root = here.parents[2]
portal = runpy.run_path(str(here/'paper_v2_portal.py'))
k, deploy, fetch, check = (portal[x] for x in ('k', 'deploy', 'fetch', 'check'))
previous = 'portal-r46-319022a024c5'
release = 'portal-r47-c26e752186b3'
js = 'assets/index-D4tSbr5m.js'
oldjs = 'assets/index-C6wCWm4z.js'
hashes = {'index.html': '1903c63f1b1d2b9a5b5d0a2c119b57c52071f71454f1287970563c9d9e5e416f',
          js: 'c26e752186b358a75ff0e78bbd447f83e580f71508e785b28db614e98ba487fd',
          'assets/index-CbXY928s.css': portal['hashes']['assets/index-CbXY928s.css']}
app = 'deploy/coder-candidate/r45/thesis/lab_papers/'
ref = '66aed2d10bdc66c48af684edcbedd5192fd156bb'
cloud = ['kubectl','-n','lab-cloud','exec','-i','cloud-0','-c','app','--']


def verify_portal():
    for path, digest in hashes.items():
        data = fetch('' if path == 'index.html' else path)
        check(hashlib.sha256(data).hexdigest() == digest, 'asset mismatch '+path)
        if path == js:
            check(b'lab_papers' not in data and b'https://cloud.lab.apple1ab.site/' in data, 'wrong portal')
    print('PASS portal hashes and Cloud entry')


def publish(folder):
    old = json.loads(k('get',deploy,'-o','json'))['spec']['template']
    new = copy.deepcopy(old)
    spec = new['spec']
    role, = spec['containers']
    check(role['name']=='portal' and role['image']==portal['image'], 'image changed')
    mounts = role['volumeMounts']
    if folder:
        portal['verify']()
        meta = json.loads((folder/'build-metadata.json').read_bytes())
        check(meta['source_ref']==ref and meta['source_verified'] and not meta['dirty']
              and meta['environment']=='production' and not meta['fixture_allowed'], 'bad build')
        meta['files'] = [f for f in meta['files'] if f['path'] in hashes]
        data = {'build-metadata.json':json.dumps(meta,indent=2)+'\n'}
        for path,digest in hashes.items():
            raw = (folder/path).read_bytes()
            check(hashlib.sha256(raw).hexdigest()==digest,'unreviewed asset')
            data[Path(path).name] = raw.decode()
        cfg = dict(apiVersion='v1',kind='ConfigMap',metadata={'name':release},immutable=True,data=data)
        if not k('get','configmap',release,'--ignore-not-found','-o','name').strip():
            k('create','-f','-',body=json.dumps(cfg))
        live = json.loads(k('get','configmap',release,'-o','json'))
        check(live['immutable'] and live['data']==data, 'unexpected config')
        spec['volumes'].append(dict(name=release,configMap=dict(name=release)))
        prior, = [m for m in mounts if m['name']==previous and m['subPath']==Path(oldjs).name]
        mounts.append(dict(prior, name=release, subPath=Path(js).name, mountPath='/usr/share/nginx/html/'+js))
    else:
        spec['volumes'] = [v for v in spec['volumes'] if v['name']!=release]
        mounts[:] = [m for m in mounts if m['name']!=release or m['subPath']!=Path(js).name]
    changed = [m for m in mounts if m['name']==(previous if folder else release)
               and m['subPath'] in ('index.html','build-metadata.json','index-CbXY928s.css')]
    check(len(changed)==3, 'unexpected portal mounts')
    for m in changed:
        m['name'] = release if folder else previous

    def patch(before, after):
        ops = [dict(op='test',path='/spec/template',value=before),
               dict(op='replace',path='/spec/template',value=after)]
        return json.loads(k('patch',deploy,'--type=json','--patch-file=/dev/stdin',
                            '-o','json',body=json.dumps(ops)))['spec']['template']

    applied = patch(old,new)
    try:
        k('rollout','status',deploy,'--timeout=120s')
        time.sleep(4)
        (verify_portal if folder else portal['verify'])()
    except BaseException:
        patch(applied,old)
        k('rollout','status',deploy,'--timeout=120s')
        raise


swap = """
import base64, ctypes, hashlib, json, os, shutil, sys
from pathlib import Path
a=Path('/var/www/html/custom_apps/lab_papers')
b=a.parent/'.r47-66aed2d1'/'papers'
def digest(p):
    if p.resolve()!=p or not p.is_dir() or any(f.is_symlink() for f in p.rglob('*')):
        raise ValueError('unsafe app tree')
    return {str(f.relative_to(p)):hashlib.sha256(f.read_bytes()).hexdigest() for f in p.rglob('*') if f.is_file()}
old,new,files=json.load(sys.stdin)
mode=sys.argv[1]
if mode=='stage' and not os.path.lexists(b.parent):
    if digest(a)!=old: raise ValueError('baseline changed')
    b.parent.mkdir(mode=0o700)
    shutil.copytree(a,b)
    for name,body in files.items():
        (b/name).parent.mkdir(exist_ok=True)
        (b/name).write_bytes(base64.b64decode(body))
if mode in ('restore','verify'): old,new=new,old
if digest(a)!=old or digest(b)!=new: raise ValueError('app state mismatch')
if mode in ('switch','restore'):
    if ctypes.CDLL(None,use_errno=True).renameat2(-100,bytes(a),-100,bytes(b),2):
        raise OSError(ctypes.get_errno(),'exchange')
    if digest(a)!=new: raise ValueError('unexpected switched app')
print('PASS Cloud',mode)
"""


def papers(mode, nav=False):
    start,end = (ref,'e7c8c7a9d7add3522eac35ededa437e8f707c267') if nav else ('c9e27de6',ref)
    probe = runpy.run_path(str(here/'paper_v2_probe.py'))
    old, new, files = {}, {}, {}
    for src,path in probe['apps']():
        if not path.startswith('lab_papers/'):
            continue
        rel = path.split('/',1)[1]
        icon = rel=='img/app.svg'
        if icon and not nav:
            continue
        before,after = [subprocess.check_output(['git','show',rev+':'+app+rel],cwd=root)
                        for rev in (end if icon else start,end)]
        check(after==src.read_bytes(),'unreviewed source')
        old[rel],new[rel] = [hashlib.sha256(x).hexdigest() for x in (before,after)]
        if icon:
            del old[rel]
        if icon or before!=after:
            files[rel] = base64.b64encode(after).decode()
    check(set(files)==({'appinfo/info.xml','img/app.svg'} if nav else {'css/r46/workspace.css','js/r46/workspace.js'}),'unexpected diff')
    subprocess.run(cloud+['python3','-IB','-c',swap.replace('.r47-66aed2d1','.r47-nav') if nav else swap,mode],check=True,
                   input=json.dumps([old,new,files]).encode())
    if mode in ('switch','restore'):
        subprocess.run(cloud+['php','occ','config:app:set','theming','cachebuster',
                              '--value='+str(int(time.time()))],check=True)


if __name__=='__main__':
    args = sys.argv[1:]
    if args in (['stage'],['switch'],['restore']):
        papers(args[0])
    elif len(args)==2 and args[0]=='nav' and args[1] in ('stage','switch','restore','verify'):
        papers(args[1],True)
    elif args==['verify']:
        papers('verify',True)
        verify_portal()
    elif args==['portal-restore']:
        publish(None)
    elif len(args)==2 and args[0]=='portal':
        publish(Path(args[1]))
    else:
        raise SystemExit('stage | switch | nav {stage,switch,verify,restore} | portal DIST | verify | portal-restore | restore')

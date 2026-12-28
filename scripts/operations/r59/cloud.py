"""Roll out the R59 Cloud apps on the verified UID-99 application volume.

No changes to data volumes, login groups, archive permissions or running workspaces.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

root = Path(__file__).resolve().parents[3]
review = root/'scripts/review/r59'
ctx = 'kubernetes-admin@lab-gpu-cloud'
k = ['kubectl', '--context', ctx, '-n', 'lab-cloud']
app = k + ['exec', '-i', 'cloud-0', '-c', 'app', '--']
baseline = 'e1f04c60f0bc75551cd03f0d6b6c3d1eb32e6fab'
papers = '4b0be6f67c2eeb7596aaaf9b34cede8af09ec9b8'
release = '5c3c1090bb1f0cda23506dbaec193c5bc3e38bb1'
apps = {
    'lab_library': ('deploy/platform/nextcloud/library/app', baseline, {
        'js/files.js', 'js/r59/library.js', 'css/r59/library.css',
        'templates/index.php', 'lib/Controller/ApiController.php',
    }),
    'lab_papers': ('deploy/coder-candidate/r45/thesis/lab_papers', papers, {
        'js/r46/workspace.js', 'css/r46/workspace.css',
    }),
    'portal_link': ('deploy/platform/nextcloud/portal_link', baseline, set())
}
legacy_static = {'js/library.js', 'css/library.css'}


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def runtime_file(relative):
    path = Path(relative)
    return (
        path.parts[0] in ('lib', 'css', 'js', 'templates', 'appinfo', 'img')
        and path.suffix in ('.js', '.css', '.php', '.xml', '.svg')
    )


def tree(ref, prefix):
    git = ['git', '-C', root]
    key = ref + ':' + prefix
    names = subprocess.check_output(git+['ls-tree','-r','--name-only',key], text=True).splitlines()
    return {name: subprocess.check_output(git + ['show', key + '/' + name])
            for name in names if runtime_file(name)}


def digests(files):
    return {n:hashlib.sha256(body).hexdigest() for n,body in files.items()}


def plan():
    result = {}
    for name, (prefix, old, changes) in apps.items():
        before, after = tree(old,prefix), tree(release,prefix)
        require(all((root/prefix/n).read_bytes() == content for n,content in after.items()),
                'unreviewed source for '+name)
        if name == 'lab_library':
            # Cached PHP pages and open browsers may still refer to the previous names.
            require(before.keys() - after.keys() == legacy_static, 'unexpected asset version transition')
            after.update({n:before[n] for n in legacy_static})
        require(before.keys() <= after.keys(), 'unexpected removal')
        files = {n:base64.b64encode(data).decode() for n,data in after.items() if data != before.get(n)}
        require(files.keys() == changes, 'unexpected release delta in '+name)
        result[name] = [digests(before), digests(after), files]
    return json.dumps(result).encode()


# Run as the application owner. Transfer only the reviewed delta. Keep the reverse
# copy on the same volume. Both sides are checked again at every phase.
operation = r"""
import base64,ctypes,hashlib,json,os,shutil,stat,subprocess,sys
from pathlib import Path

def require(value, msg):
    if not value: raise RuntimeError(msg)

def digest(directory):
    require(directory.is_dir() and directory.resolve()==directory, 'invalid application directory')
    result = {}
    for src in directory.rglob('*'):
        mode = src.lstat().st_mode
        if stat.S_ISDIR(mode): continue
        require(stat.S_ISREG(mode) and src.resolve()==src, 'unexpected file type')
        result[str(src.relative_to(directory))] = hashlib.sha256(src.read_bytes()).hexdigest()
    return result

def swap(a,b):
    if ctypes.CDLL(None, use_errno=True).renameat2(-100, bytes(a), -100, bytes(b), 2):
        raise OSError(ctypes.get_errno(), 'directory exchange failed')

os.umask(0o077)
mode, ref = sys.argv[1:]
parent = Path('/var/www/html/custom_apps')
require(os.geteuid()==99 and parent.resolve()==parent,'unexpected user or application volume')
dest = parent/('.r59-'+ref)
if os.path.lexists(dest):
    require(dest.is_dir() and dest.resolve()==dest and dest.stat().st_uid==99
            and dest.stat().st_mode & 0o077 == 0, 'bad release directory')
plan = json.load(sys.stdin)
if mode == 'stage' and not dest.exists():
    require(all(digest(parent/name)==old for name,(old,new,files) in plan.items()), 'live app changed')
    dest.mkdir(mode=0o700)
pairs = []
for name, (old,new,files) in plan.items():
    a,b=parent/name,dest/name
    live = digest(a)
    if not files:
        require(live==old==new,'companion app changed '+name)
        print(name,'unchanged',len(old))
        continue
    if mode=='stage' and not os.path.lexists(b):
        require(live==old,'unrecognized app')
        work=dest/(name+'.building')
        shutil.copytree(a,work)
        for filename,content in files.items():
            path=work/filename
            require(path.is_relative_to(work) and path.resolve()==path, 'bad release path')
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(base64.b64decode(content,validate=True))
        require(digest(work)==new,'incomplete staging')
        os.rename(work,b)
    other=digest(b) if os.path.lexists(b) else None
    if live==old and other in (new,None): state='prior'
    elif live==new and other==old: state='released'
    else: raise RuntimeError('unexpected application or rollback digest '+name)
    print(name,state,len(live),'alternate',len(other or {}))
    if mode=='inspect': continue
    require(other is not None,'run stage first')
    if mode in ('stage','switch'):
        require(state=='prior','release already installed')
        for path in files:
            if path.endswith('.php'):
                subprocess.run(['php','-l',b/path],check=True,stdout=subprocess.DEVNULL)
        require(all((b/n).stat().st_mtime > 0 for n in new),'bad staged timestamp')
    if mode=='verify': require(state=='released','not released')
    if mode=='stage': continue
    if (mode=='switch' and state=='prior') or (mode=='restore' and state=='released'):
        pairs.append((a,b,live,other))

changed=[]
try:
    for a,b,old,new in pairs:
        require(digest(a)==old and digest(b)==new,'concurrent change')
        swap(a,b)
        changed.append((a,b))
        require(digest(a)==new and digest(b)==old,'bad switch')
        print('PASS atomic exchange',a.name)
except BaseException:
    for a,b in reversed(changed): swap(a,b)
    raise
"""



def current():
    require(subprocess.check_output(['kubectl','config','current-context'], text=True).strip()==ctx, 'wrong cluster')
    pod = json.loads(subprocess.check_output(k+['get','pod','cloud-0','-o','json'], timeout=20))
    require(pod['spec']['nodeName']=='lab-control-02' and not pod['metadata'].get('deletionTimestamp')
            and pod['status']['phase']=='Running' and len(pod['status']['containerStatuses'])==4
            and all(a['ready'] for a in pod['status']['containerStatuses']), 'Cloud must be healthy')
    state = json.loads(subprocess.check_output(app+['php','occ','status','--output=json'],timeout=30))
    require(state['versionstring']=='34.0.6' and not state['maintenance'] and not state['needsDbUpgrade'], 'unexpected Cloud release')
    return pod['metadata']['uid']


def apply(mode, payload, *, revision=release):
    subprocess.run(app+['python3','-IB','-c',operation,mode,revision[:12]],
                   input=payload, check=True,timeout=50)
    if mode in ('switch','restore'):
        subprocess.run(app+['php','occ','config:app:set','theming','cachebuster','--value='+str(int(time.time()))],
                       check=True,timeout=30)


def inventory():
    for name,markers in [('lab_papers', ['/submit','/withdraw','/me']),
                         ('lab_library',['/api/init','/api/complete','/api/status','/api/retry'])]:
        routes = subprocess.check_output(app+['php','occ','router:list',name], text=True,timeout=35)
        require(all(value in routes for value in markers),'incorrect routes '+name)
    print('PASS app routes')


def verify():
    # Authenticated reads only. Keep UI tests separate from file and archive writes.
    for user, pages in [('qa','papers add datasets models exchange fromfiles'),
                        ('b','detail datasets models exchange'),('a','papers add'),
                        ('teacher','detail datasets models'),('admin','detail people datasets models')]:
        subprocess.run([sys.executable,'-IBu',review/'cloud.py','--strict','--assets','--no-screens',
                        '--label','release-'+user,'--user',user,'--pages',*pages.split(),
                        '--widths','1360','390'], check=True, cwd=root,timeout=180)
    print('PASS 5 Cloud identities, scoped mounts, assets, library actions, paper detail and portal navigation')


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['inspect','stage','release','verify','restore'])
    mode=parser.parse_args().mode
    uid = current()
    payload = plan()
    inventory()
    if mode == 'release':
        apply('stage',payload)
        require(current()==uid,'pod changed before rollout')
        try:
            apply('switch',payload)
            apply('verify',payload)
            inventory()
            # Apache caches PHP file checks for 60s. Old markup still has both legacy assets.
            print('Waiting for PHP revalidation before fresh browser checks')
            time.sleep(65)
            verify()
            require(current()==uid,'pod changed during checks')
        except BaseException:
            require(current()==uid,'pod changed, verify both app digests before restoring')
            apply('restore',payload)
            inventory()
            print('Previous apps restored')
            raise
    else:
        apply(mode,payload)
        if mode=='verify':
            verify()
        if mode=='restore':
            inventory()
    require(current()==uid,'unexpected pod change')
    print('PASS R59 Cloud',mode,'unchanged Pod, no archive writes or role changes')


if __name__=='__main__':
    main()

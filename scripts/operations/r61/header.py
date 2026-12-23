"""Apply only the signed-in navigation of the portal_link app on Cloud 02."""
import argparse
import base64
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

here = Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'r59'))
import cloud
from cloud import require, root

revision='bd913696120ddd25e4aaee97628f1911d88c5474'
changes={'lib/AppInfo/Application.php','lib/Listener/PortalHeader.php','css/r61/header.css','js/r61/header.js'}
test=root/'scripts/review/r61/header.py'


def plan():
    result={}
    for name,(prefix,_,_) in cloud.apps.items():
        before=cloud.tree(cloud.release,prefix)
        after=cloud.tree(revision,prefix)
        require(before.keys()<=after.keys() and all((root/prefix/n).read_bytes()==b for n,b in after.items()),
                'unreviewed changes in '+name)
        if name=='lab_library':
            legacy=cloud.tree(cloud.baseline,prefix)
            for n in cloud.legacy_static:
                require(n not in before and n not in after,'legacy asset conflict')
                before[n]=after[n]=legacy[n]
        files={n:base64.b64encode(body).decode() for n,body in after.items() if before.get(n)!=body}
        require(files.keys()==(changes if name=='portal_link' else set()),'unexpected delta in '+name)
        result[name]=[cloud.digests(before),cloud.digests(after),files]
    return json.dumps(result).encode()


def check_roles():
    for role in ['qa','a','b','teacher','admin']:
        options=[] if role=='qa' else ['--smoke']
        subprocess.run([sys.executable,'-IBu',test,role,*options],timeout=200,check=True,cwd=root)
    cloud.verify()


def run(mode):
    uid=cloud.current()
    payload=plan()
    def apply(phase):
        require(uid==cloud.current(),'Cloud pod changed')
        cloud.apply(phase,payload,revision=revision)
    cloud.inventory()
    if mode=='release':
        apply('stage')
        try:
            apply('switch')
            apply('verify')
            cloud.inventory()
            print('Waiting for PHP revalidation before browser checks')
            time.sleep(65)
            check_roles()
            apply('verify')
        except BaseException:
            apply('restore')
            cloud.inventory()
            print('Previous portal_link restored')
            raise
    else:
        apply(mode)
        if mode=='verify':
            check_roles()
        if mode=='restore':
            cloud.inventory()
    require(uid==cloud.current(),'Cloud pod changed')
    print('PASS R61',mode,'same Cloud Pod and role rules, library and papers unchanged')


if __name__=='__main__':
    os.umask(0o077)
    args=argparse.ArgumentParser()
    args.add_argument('mode',choices=['inspect','stage','release','verify','restore'])
    mode=args.parse_args().mode
    folder=root/'target/r61'
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (folder/'header.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('Cloud navigation check already running')
        run(mode)

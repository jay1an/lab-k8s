"""Exercise the operator's actual app archive and OCC configuration on isolated Nextcloud."""
from pathlib import Path
import os
import runpy
import sys
import subprocess
import shutil

root = Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'deploy/platform/nextcloud/library'))
from integration_test import Case, DEFAULT_REVIEW

def main():
    c=Case(DEFAULT_REVIEW)
    op=runpy.run_path(str(root/'scripts/operations/nextcloud-library-direct.py'))
    g=op['activate'].__globals__
    try:
        c.setup()
        home=c.root/'program'
        home.mkdir()
        opath=home/'operator.py'
        opath.write_text('fixture')
        apps=c.instance/'nextcloud/apps'
        queue=c.instance/'data/.lab-library-direct-r45'
        def incoming(args,data):
            assert args[:2]==['sh','-ec'] and args[-1]==str(queue)
            subprocess.run(['sh','-ec',args[2].replace('/var/www/html/custom_apps',str(apps)),'stage',str(queue)],
                           input=data,check=True,cwd=home)
        def occ(*args):
            return c.occ(*args).stdout.strip()
        def read(cmd):
            import json
            return json.loads(occ(cmd,'--output=json'))
        g.update(home=home,queue=str(queue),old=opath,backup=home/'backup',flag=home/'enabled',
                 direct=home/'publisher.py',state=home,target=str(apps/'lab_library'),
                 old_digest=g['hashlib'].sha256(opath.read_bytes()).hexdigest(),
                 system=lambda *a:'active',run=lambda *a,**kw:None,
                 cloud=dict(incoming=incoming,occ=occ,link=dict(healthy=lambda:None,probe=lambda m:[0,200,'',True])))
        g['auto']['occ']=read
        op['activate']()
        op['verify']()
        op['restore']()
        assert opath.read_text()=='fixture' and 'lab_library' in read('app:list')['disabled']
        assert queue.is_dir() and not (home/'enabled').exists()
        print('PASS isolated archive, configuration and rollback (simulated systemd)')
    finally:
        c.cleanup()

if __name__=='__main__': main()

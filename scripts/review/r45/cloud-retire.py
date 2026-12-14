"""Isolated Nextcloud. No production credentials, mounts or systemd."""
from pathlib import Path
import runpy
import sys
import os

root = Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'deploy/platform/nextcloud/library'))
from integration_test import Case, DEFAULT_REVIEW, must

op = runpy.run_path(str(root/'scripts/operations/nextcloud-library-retire.py'))


def test():
    c = Case(DEFAULT_REVIEW)
    try:
        c.setup()
        a = op['a']
        a['DATA'] = c.instance/'data'
        a['inbox'] = lambda uid:a['DATA']/uid/'files/Library Uploads'
        a['run'] = lambda *args,**kw:c.occ(*args[len(a['OCC']):])
        op['d']['cloud']['occ'] = lambda *args:c.occ(*args).stdout.strip()
        op['defaults']()
        password = 'New-Sample-QA-7!'
        must([str(c.instance/'php'),'nextcloud/occ','user:add','--password-from-env','newstudent'],
             cwd=c.instance,env=dict(os.environ,OC_PASS=password))
        assert c.dav('newstudent',password,'PROPFIND','/remote.php/dav/files/newstudent/',
                     headers={'Depth':'0'})==207
        assert not list((a['DATA']/'newstudent/files').iterdir())
        print('PASS new account with no stock files',flush=True)
        users = ['student1','student2']
        path = a['inbox']('student1')
        (path/'results/datasets').mkdir(parents=True)
        extra = path/'models/private.txt'
        extra.write_text('keep')
        for kind in ('file','link'):
            if kind=='link':
                extra.unlink()
                extra.symlink_to(c.root)
            try:
                op['folders'](users,users,'check')
            except a['Stop']:
                pass
            else:
                raise AssertionError('foreign content accepted')
        extra.unlink()
        op['folders'](users,users,'check')
        op['folders'](users,users,'apply')
        op['scan'](users)
        url = '/remote.php/dav/files/student1/Library%20Uploads'
        def status():
            return c.dav('student1','Tmp-Student1-9x','PROPFIND',url,headers={'Depth':'0'})
        assert status()==404
        assert (path.parent/'Documents/Readme.md').is_file()
        op['folders'](users,users,'rollback')
        for uid in users:
            c.occ('files:scan','--path='+uid+'/files/Library Uploads')
        assert status()==207
        print('PASS isolated config, guard, empty removal, shallow scan and restore')
    finally:
        c.cleanup()


if __name__=='__main__':
    test()

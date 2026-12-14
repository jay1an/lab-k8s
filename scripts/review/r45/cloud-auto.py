"""Verify the operator's inbox, scoped refresh and W1 publication on disposable Nextcloud."""
import json
import os
from pathlib import Path
import runpy
import sys
import requests
from unittest.mock import patch

root=Path(__file__).resolve().parents[3]
library=root/'deploy/platform/nextcloud/library'
sys.path.insert(0,str(library))
from integration_test import Case, DEFAULT_REVIEW
from publisher import Publisher

stage=runpy.run_path(str(root/'scripts/operations/nextcloud-library-auto.py'))
g=stage['worker'].__globals__


def main():
    case = Case(DEFAULT_REVIEW)
    try:
        dav = case.dav
        def initial(user,pwd,method,path,*args,**kwargs):
            if method!='MKCOL':
                return dav(user,pwd,method,path,*args,**kwargs)
        with patch.object(case,'dav',initial):
            case.setup()
        users=['student1','student2']
        for i,uid in enumerate(users,1):
            assert case.dav(uid,"Tmp-Student%d-9x"%i,"PROPFIND","/remote.php/dav/files/"+uid+"/",headers={"Depth":"0"})==207
        cmd = [str(case.instance/'php'),str(case.instance/'nextcloud/occ')]
        g.update(WORKER_UID=os.geteuid(),OCC=cmd,NAS=case.nas,DATA=case.instance/'data',STATE=case.root/'state',STAGE=case.nas/'.stage')
        assert stage['occ']('encryption:status')['enabled'] is False
        (case.root/'state').mkdir()
        def work(init):
            with patch.object(os,'getegid',return_value=99):
                stage['worker'](users,init,Publisher)
            stage['refresh'](users,init)
        work(True)
        props=runpy.run_path(str(root/'scripts/operations/nextcloud-library-verify.py'))['props']
        props.__globals__['nc']=case.base
        with requests.Session() as sess:
            sess.trust_env=False
            sess.auth=('student1','Tmp-Student1-9x')
            for folder in ('','/datasets','/models','/results'):
                code,perms=props(sess,'student1','Library%20Uploads'+folder)
                assert code==207 and 'C' in perms, (code,perms)
        for i in (1,2):
            sample=case.root/("sample"+str(i))
            sample.write_bytes(str(i).encode())
            for name in ('datasets','models'):
                assert case.upload('student'+str(i),'Tmp-Student'+str(i)+'-9x',name+'/auto.txt',sample)==201
        work(False)
        for name in ('datasets','models'):
            assert case.get('student2','Tmp-Student2-9x','/remote.php/dav/files/student2/'+name+'/auto.txt')==(200,b'1')
            status,body=case.get('student2','Tmp-Student2-9x','/remote.php/dav/files/student2/Library%20Uploads/results/'+name+'/auto.txt.json')
            assert status==200 and json.loads(body)['status']=='conflict'
            assert (case.nas/name/'auto.txt').read_bytes()==b'1'
        assert not (case.root/'state/refresh').exists()
        folder=stage['inbox']('student2')
        folder.rename(folder.with_name('moved'))
        assert case.upload('student1','Tmp-Student1-9x','datasets/another.txt',sample)==201
        work(False)
        assert (case.nas/'datasets/another.txt').read_bytes()==b'2'
        print('PASS: inbox initialization, DAV uploads, scoped scans, cross-user reads and conflict receipts')
    finally:
        case.cleanup()


if __name__=='__main__':
    main()

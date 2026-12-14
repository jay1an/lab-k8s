"""Disposable Nextcloud test for library read-only publication, scopes and rollback."""
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

import requests

root = Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'deploy/platform/nextcloud/library'))
from integration_test import Case, DEFAULT_REVIEW

operator = runpy.run_path(str(root/'scripts/operations/nextcloud-library-read.py'))
dav = runpy.run_path(str(root/'scripts/operations/nextcloud-library-verify.py'))['props']


def main():
    case = Case(DEFAULT_REVIEW)
    try:
        occ = case.occ
        with patch.object(case, 'occ', lambda cmd,*args: None if cmd=='files_external:create' else occ(cmd,*args)):
            case.setup()
        occ('group:removeuser','lab-students','student2')
        occ('group:add', operator['admins'])
        occ('group:adduser',operator['admins'],'admin')
        cmd = [str(case.instance/'php'), str(case.instance/'nextcloud/occ')]
        runner = operator['ReadOnly'](dict(data_root=str(case.root/'unused'), nas_mount=str(case.nas),
            sources={n:str(case.nas/n) for n in ('datasets','models')},occ=cmd,submit_members_command=cmd,
            submit_group='lab-students', state_file=str(case.root/'scope.json')))
        dav.__globals__['nc'] = case.base
        with patch('os.geteuid',return_value=0):
            runner.publish()
            runner.publish()
            for uid, password, visible in [('student1','Tmp-Student1-9x',True),
                                           ('student2','Tmp-Student2-9x',False),
                                           ('admin','R45-Library-Temp-9x',True)]:
                with requests.Session() as session:
                    session.trust_env=False
                    session.auth=(uid,password)
                    for folder in ('datasets','models'):
                        status,perms = dav(session,uid,folder)
                        print(uid,folder,status,perms,flush=True)
                        assert status == (207 if visible else 404)
                        if visible:
                            assert case.dav(uid,password,'PUT','/remote.php/dav/files/'+uid+'/'+folder+'/existing.txt',
                                            data=case.nas/folder/'existing.txt') == 403
            runner.remove()
            assert not runner.mounts() and not (case.root/'unused').exists()
    finally:
        case.cleanup()


if __name__ == '__main__':
    main()

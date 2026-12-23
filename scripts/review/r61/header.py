"""Nextcloud 34 header test on disposable SQLite or authorized read-only lab roles."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

root=Path(__file__).resolve().parents[3]
src=root/'deploy/platform/nextcloud'
out=root/'target/r61'
os.umask(0o077)


def run(base,cookies,role,smoke):
    out.mkdir(mode=0o700,parents=True,exist_ok=True)
    payload=json.dumps(dict(base=base,cookies=cookies,role=role,smoke=smoke))
    subprocess.run(['node',Path(__file__).with_suffix('.cjs')],input=payload,text=True,cwd=root,timeout=180,check=True)


def isolated():
    sys.path.insert(0,str(src/'library'))
    import app_integration_test as app
    case=app.Case(str(root/'target/review-r45.Q8MXYK2w'))
    try:
        case.setup()
        for name,where in [('lab_library',src/'library/app'),('portal_link',src/'portal_link')]:
            shutil.copytree(where,case.instance/'nextcloud/apps'/name)
            case.occ('app:enable',name)
        case.occ('app:disable','firstrunwizard')
        case.occ('config:app:set','lab_library','student_group','--value=lab-students')
        session,_=app.login(case,'student1','Tmp-Student1-9x')
        r=session.get(case.base+'/index.php/apps/portal_link/',timeout=8,allow_redirects=False)
        assert r.status_code==303 and r.headers['Location']=='https://coder.lab.apple1ab.site/lab/'
        cookies=[dict(url=case.base,name=k,value=v) for k,v in session.cookies.items()]
        run(case.base,cookies,'isolated',False)
    finally:
        case.cleanup()


def live(role,smoke):
    sys.path.insert(0,str(root/'scripts/review/r59'))
    import cloud
    accounts=cloud.accounts
    accounts['teacher']='r45-teacher'
    assert cloud.base=='https://cloud.lab.apple1ab.site'
    actor=cloud.t.w.a if role=='qa' else next(a for a,_ in cloud.cloud['accounts']() if a['username']==accounts[role])
    def check(session,profile):
        assert profile['id']==cloud.cloud['pilot']['mapped'](1,actor['idp_user_id'])
        cookies=[dict(name=c.name,value=c.value,url=cloud.base,secure=True,httpOnly=c.has_nonstandard_attr('HttpOnly'))
                 for c in session.cookies if c.domain.lstrip('.')=='cloud.lab.apple1ab.site']
        run(cloud.base,cookies,role,smoke)
        return True
    cloud.t.require(cloud.cloud['pilot']['login'](actor,1,cloud.base+'/apps/user_oidc/code',check) is not None,'Cloud identity')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('role',choices=['isolated','qa','a','b','teacher','admin'])
    parser.add_argument('--smoke',action='store_true')
    args=parser.parse_args()
    if args.role=='isolated':
        isolated()
    else:
        live(args.role,args.smoke)

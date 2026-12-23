"""Read-only, real-account browser checks. Credentials stay in memory and are never passed on the command line."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'scripts/operations/r58'))
import trial as t

accounts={'qa':'r44qaabf396','a':'r22a','b':'r22b','admin':'r8-admin'}


def browser(options):
    folder=root/'target/r59'/options.label
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    account=t.w.a if options.user=='qa' else next(a for a,_ in t.auth.cloud['accounts']() if a['username']==accounts[options.user])
    with t.w.login(account) as session:
        cookies=[dict(name=c.name,value=c.value,url='https://coder.lab.apple1ab.site',secure=True,
                      httpOnly=c.has_nonstandard_attr('HttpOnly')) for c in session.cookies
                 if c.domain.lstrip('.') in ('coder.lab.apple1ab.site','lab.apple1ab.site')]
        args=dict(vars(options),cookies=cookies,folder=str(folder))
        subprocess.run(['node',Path(__file__).with_suffix('.cjs')],input=json.dumps(args),text=True,cwd=root,check=True,
             timeout=90+len(options.pages or range(18))*22)


if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('--preview',type=lambda x:str(Path(x).resolve(strict=True)))
    parser.add_argument('--user',choices=accounts,default='b')
    parser.add_argument('--widths',nargs='+',type=int,default=[1360,390])
    parser.add_argument('--pages',nargs='+')
    parser.add_argument('--example-revision',default='HEAD',help='Git revision for the student example download')
    parser.add_argument('--label',default='live')
    parser.add_argument('--dark',action='store_true')
    parser.add_argument('--scale',type=float,choices=[.6,.75,1],default=1)
    parser.add_argument('--strict',action='store_true')
    parser.add_argument('--viewport',action='store_true')
    parser.add_argument('--no-screens',action='store_true')
    args=parser.parse_args()
    t.require(args.label.replace('-','').isalnum() and all(310<=w<=2200 for w in args.widths),'options')
    browser(args)

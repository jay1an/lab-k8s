"""Switch the existing timer to direct publication, retire empty inboxes and disable account samples."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import time

here = Path(__file__).resolve().parent
d = runpy.run_path(str(here/'nextcloud-library-direct.py'))
a = d['auto']
require, system = d['require'], d['system']
home, timer, service = d['home'], d['timer'], d['service']
flag = home/'direct-only'
previous = '8939c658c52553c47be19a7a7d3c445ebf66698ec2f9a21e986800b3e28fdfb2'
teacher = hashlib.sha256(b'1_0_/lab-teachers').hexdigest()
empty_tree = {'datasets':{}, 'models':{}, 'results':{'datasets':{}, 'models':{}}}
flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY


def visit(parent, name, layout, remove):
    if name not in os.listdir(parent):
        return
    fd = os.open(name,flags,dir_fd=parent)
    try:
        require(set(os.listdir(fd)) <= layout.keys(),'Unexpected inbox content. Retained.')
        for child,sub in layout.items():
            visit(fd,child,sub,remove)
    finally:
        os.close(fd)
    if remove:
        os.rmdir(name,dir_fd=parent)


def folders(members, users, mode):
    for uid in users:
        base = a['DATA']/uid/'files'
        a['real'](base)
        fd = os.open(base,flags)
        try:
            if uid in members:
                if mode=='rollback':
                    require('Library Uploads' not in os.listdir(fd),'Existing folder. Refusing re-enrollment.')
                else:
                    visit(fd,'Library Uploads',empty_tree,mode=='apply')
            if mode=='apply':
                for name in ('Documents','Photos','模板'):
                    if name in os.listdir(fd):
                        sub = os.open(name,flags,dir_fd=fd)
                        try:
                            empty = not os.listdir(sub)
                        finally:
                            os.close(sub)
                        if empty:
                            os.rmdir(name,dir_fd=fd)
        finally:
            os.close(fd)
    if mode=='rollback':
        for uid in members:
            path = a['inbox'](uid)
            path.mkdir(mode=0o750)
            for name in empty_tree:
                (path/name).mkdir(mode=0o750)


def limited(members, users, mode):
    pid = os.fork()
    if pid==0:
        try:
            os.setgroups([])
            os.setgid(99)
            os.setuid(99)
            os.umask(0o027)
            folders(members,users,mode)
        except BaseException:
            os._exit(1)
        os._exit(0)
    require(os.waitpid(pid,0)[1]==0,'Folder check failed. Inspect nonempty or changed folders before proceeding.')


def scan(users):
    for uid in users:
        a['run'](*a['OCC'],'files:scan','--shallow','--path='+uid+'/files',timeout=180)


def defaults():
    for key in ('skeletondirectory','templatedirectory'):
        d['cloud']['occ']('config:system:set',key,'--type=string','--value=')
        require(d['cloud']['occ']('config:system:get',key)=='','Account defaults unchanged')


def main(mode):
    require(os.getuid()==0,'Use sudo on the control node')
    os.umask(0o077)
    a['preflight']()
    a['real'](home)
    require(home.stat().st_uid==0 and not home.stat().st_mode & 0o022,'Unexpected operator owner')
    require(system('is-active',timer)=='active' and d['flag'].is_file() and
            d['name'] in a['occ']('app:list')['enabled'],'Direct application inactive')
    require(d['direct'].read_bytes()==(d['lib']/'publisher.py').read_bytes(),'Publisher changed')
    source = (here/'nextcloud-library-auto.py').read_bytes()
    installed = d['old'].read_bytes()
    require(installed==source or hashlib.sha256(installed).hexdigest()==previous,'Operator changed')
    members = json.loads((a['BASE']/'r45-members.json').read_text())
    require(len(members)==4 and sorted(members)==a['eligible'](),'Enrollment changed')
    users = sorted(set(members) | set(a['occ']('group:list','--limit=1000')[teacher]))
    require(len(users)==5 and all(re.fullmatch('[0-9a-f]{64}',u) for u in users),'Account set changed')
    if mode=='rollback':
        require(flag.is_file() and installed==source,'No retirement to roll back')
    limited(members,users,'check')
    print('Four inboxes clear. Five account roots checked. Sample defaults and empty directories only.')
    if not mode:
        return
    system('stop',timer)
    try:
        for _ in range(60):
            if system('show',service,'-p','ActiveState','--value')=='inactive':
                break
            time.sleep(1)
        else:
            raise a['Stop']('Publisher busy')
        require(system('show',service,'-p','Result','--value')=='success' and
                not any((d['state']/k).exists() for k in ('direct-error','refresh')),'Publication incomplete')
        if mode=='apply':
            limited(members,users,'check')
            defaults()
            if installed!=source:
                d['write'](d['old'],source)
            d['write'](flag,b'1\n')
            limited(members,users,mode)
            scan(users)
        else:
            limited(members,users,mode)
            for uid in members:
                a['run'](*a['OCC'],'files:scan','--path='+uid+'/files/Library Uploads',timeout=180)
            flag.unlink()
        a['run']('/usr/bin/systemctl','start',service,timeout=300)
    finally:
        system('start',timer)
    require(system('is-active',timer)=='active','Check timer')
    print('PASS: publication cycle and timer. Direct only:',flag.is_file())


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    for key in ('apply','rollback'):
        group.add_argument('--'+key,action='store_const',const=key,dest='mode')
    try:
        with open('/run/lock/lab-candidate-a1.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            main(parser.parse_args().mode)
    except (a['Stop'],RuntimeError) as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        raise SystemExit('Retirement stopped: '+type(exc).__name__) from None

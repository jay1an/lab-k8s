"""02 root bootstrap over an authenticated SSH pipe. No DNS switch."""
import grp
import os
from pathlib import Path
import pwd
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile


def check(ok):
    if not ok:
        raise RuntimeError('02 edge installation guard')


def run(*args,**kw):
    subprocess.run(args,check=True,timeout=60,**kw)


def install():
    os.umask(0o077)
    check(os.getuid()==0 and os.uname().nodename=='lab-control-02' and
          Path('/etc/machine-id').read_text().strip()=='06ad7c7d67d14b999bf0a196f0142435')
    base=Path('/opt/lab-edge')
    unit=Path('/etc/systemd/system/lab-edge.service')
    store=Path('/var/lib/lab-edge-tls')
    check(not any(os.path.lexists(p) for p in [base,unit,store]))
    with tempfile.TemporaryDirectory(dir='/opt') as d:
        folder=Path(d)
        data=None
        with tarfile.open(fileobj=sys.stdin.buffer,mode='r|') as tar:
            for member in tar:
                p=Path(member.name)
                check(member.isfile() and not p.is_absolute() and '..' not in p.parts and
                      (p.parts[0]=='site' or member.name in ('caddy.json','lab-edge.service','caddy',
                                                           'edge_tls.py','initial.json')))
                if member.name=='initial.json':
                    data=tar.extractfile(member).read()
                    continue
                out=folder/p
                out.parent.mkdir(exist_ok=True,parents=True)
                with out.open('xb') as f:
                    shutil.copyfileobj(tar.extractfile(member),f)
                out.chmod(0o755 if p.name=='caddy' else 0o644)
        check(data and (folder/'site').is_dir() and (folder/'caddy').is_file())
        run('useradd','--system','--user-group','--no-create-home','--home-dir','/var/lib/lab-edge',
            '--shell','/usr/sbin/nologin','lab-edge')
        user=pwd.getpwnam('lab-edge')
        store.mkdir(mode=0o700)
        os.chown(store,user.pw_uid,user.pw_gid)
        try:
            for path in [folder,*folder.rglob('*')]:
                if path.is_dir():
                    path.chmod(0o755)
            folder.rename(base)
            run('runuser','-u','lab-edge','--','/usr/bin/python3','-IB',str(base/'edge_tls.py'),'receive',input=data)
            run('runuser','-u','lab-edge','--',str(base/'caddy'),'validate','--config',str(base/'caddy.json'))
            shutil.copy2(base/'lab-edge.service',unit)
            run('systemctl','daemon-reload')
            run('systemctl','enable','--now','lab-edge.service')
            run('systemctl','is-active','lab-edge.service')
        except BaseException:
            if unit.is_file():
                subprocess.run(['systemctl','disable','--now',unit.name])
                unit.unlink()
                run('systemctl','daemon-reload')
            if base.exists():
                base.rename(folder)
            shutil.rmtree(store)
            run('userdel','lab-edge')
            raise
        print('PASS 02 gateway active on 192.168.1.206:443. DNS unchanged.')


if __name__=='__main__':
    install()

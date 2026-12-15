"""Prepare the private NAS receiver on 01. Activation is separate."""
import os
from pathlib import Path
import runpy
import subprocess
import sys

here=Path(__file__).resolve().parent
home=Path('/usr/local/lib/lab-paper-receiver')
store=Path('/mnt/nas/research-archive/manifests/lab-papers-v1')
timer='lab-paper-receiver.timer'
unit=Path('/etc/systemd/system')
service="""[Unit]
Description=Confirm private paper archives and publish read-only receipts
RequiresMountsFor=/mnt/nas/research-archive
[Service]
Type=oneshot
ExecStart=/usr/bin/setpriv --reuid=99 --regid=99 --clear-groups /usr/bin/python3 -IB /usr/local/lib/lab-paper-receiver/nextcloud-paper-receiver.py --MODE
ProtectHome=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/mnt/nas/research-archive/manifests/lab-papers-v1
NoNewPrivileges=true
UMask=0077
TimeoutStartSec=2h
"""


def check(ok):
    if not ok:
        raise RuntimeError('paper job guard')


def save(p,data,mode):
    if not p.exists():
        with p.open('xb') as f:
            f.write(data)
            os.fchmod(f.fileno(),mode)
    check(p.resolve()==p and p.is_file() and p.stat().st_uid==0 and
          not p.stat().st_mode&0o022 and p.read_bytes()==data)


def prepare():
    home.mkdir(mode=0o755,exist_ok=True)
    check(home.resolve()==home and home.stat().st_uid==0 and not home.stat().st_mode&0o022)
    for name in ['nextcloud-paper-bridge.py','nextcloud-paper-receiver.py']:
        save(home/name,(here.parent/name).read_bytes(),0o644)
    subprocess.run(['setpriv','--reuid=99','--regid=99','--clear-groups','/usr/bin/python3',
                    '-IB',str(home/'nextcloud-paper-receiver.py'),'--prepare'],check=True,cwd='/')
    check(store.resolve()==store and store.stat().st_uid==99 and not store.stat().st_mode&0o077)
    for mode,suffix,schedule in [('cycle','','OnBootSec=3min\nOnUnitInactiveSec=45s'),
                                 ('audit','-audit','OnCalendar=*-*-* 05:45:00\nPersistent=true')]:
        name='lab-paper-receiver'+suffix
        target=unit/(name+'.service')
        body=service.replace('--MODE','--'+mode)
        previous=body.replace('ExecStart=/usr/bin/setpriv --reuid=99 --regid=99 --clear-groups ',
                              'User=99\nGroup=99\nExecStart=')
        if target.exists() and target.read_text()==previous:
            check(target.resolve()==target and target.stat().st_uid==0)
            tmp=target.with_suffix('.candidate')
            save(tmp,body.encode(),0o644)
            tmp.replace(target)
        save(target,body.encode(),0o644)
        save(unit/(name+'.timer'),('[Unit]\nDescription=Private paper '+mode+
             '\n[Timer]\n'+schedule+'\nAccuracySec=5s\n[Install]\nWantedBy=timers.target\n').encode(),0o644)
    subprocess.run(['systemctl','daemon-reload'],check=True)
    print('PASS private receiver job files and restricted NAS directories')


if __name__=='__main__':
    check(os.getuid()==0 and os.uname().nodename=='lab-control-01')
    check(sys.argv[1:] in (['--prepare'],['--enable']))
    prepare()
    if sys.argv[1]=='--enable':
        for suffix in ['','-audit']:
            label='lab-paper-receiver'+suffix
            subprocess.run(['systemctl','start',label+'.service'],check=True)
            subprocess.run(['systemctl','enable','--now',label+'.timer'],check=True)

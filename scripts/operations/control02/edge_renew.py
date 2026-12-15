"""01 only. Dedicated delivery key, pinned 02 host, no DNS credentials sent."""
import os
import hashlib
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys

base=Path('/var/lib/lab-edge-send')
program=Path('/usr/local/lib/lab-edge-send')
unit=Path('/etc/systemd/system')


def check(ok):
    if not ok:
        raise RuntimeError('edge sender guard')


def prepare():
    base.mkdir(mode=0o700,exist_ok=True)
    check(base.resolve()==base and base.stat().st_uid==0 and not base.stat().st_mode&0o077)
    key=base/'send'
    if not key.exists():
        subprocess.run(['ssh-keygen','-q','-t','ed25519','-N','','-C','lab-edge-certificate-delivery','-f',str(key)],check=True)
    print((base/'send.pub').read_text().strip())


def install():
    host=sys.stdin.readline().strip()
    check(hashlib.sha256((host+'\n').encode()).hexdigest()=='27445b10277a1a0fa8cd1aad8674d4a7c7aaac6a754783c129be2afa29637468')
    (base/'known_hosts').write_text('192.168.1.206 '+host+'\n')
    program.mkdir(mode=0o700,exist_ok=True)
    for filename in ['edge_tls.py','edge_renew.py']:
        shutil.copyfile(Path(__file__).with_name(filename),program/filename)
    for suffix,text in [('service','''[Unit]
Description=Deliver renewed lab web certificates to 02
After=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -IB /usr/local/lib/lab-edge-send/edge_renew.py --send
ProtectSystem=strict
ProtectHome=true
NoNewPrivileges=true
PrivateTmp=true
UMask=0077
'''),('timer','''[Unit]
Description=Refresh 02 certificates after ACME renewal
[Timer]
OnCalendar=*-*-* 04:15:00
Persistent=true
[Install]
WantedBy=timers.target
''')]:
        p=unit/('lab-edge-send.'+suffix)
        check(not p.exists() or p.read_text()==text)
        p.write_text(text)
        p.chmod(0o644)
    for args in [['daemon-reload'],['start','lab-edge-send.service'],['enable','--now','lab-edge-send.timer']]:
        subprocess.run(['systemctl',*args],check=True)


def send():
    data=runpy.run_path(str(program/'edge_tls.py'))['bundle']()
    subprocess.run(['ssh','-T','-F','/dev/null','-i',str(base/'send'),'-o','BatchMode=yes',
                    '-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10',
                    '-o','UserKnownHostsFile='+str(base/'known_hosts'),'lab-edge-delivery@192.168.1.206',
                    'receive'],check=True,input=data,timeout=35)
    print('PASS delivered certificate pair')


if __name__=='__main__':
    os.umask(0o077)
    check(os.geteuid()==0 and os.uname().nodename=='lab-control-01')
    {'--prepare':prepare,'--install':install,'--send':send}[sys.argv[1]]()

"""02 only. Single-purpose certificate receiver, no command shell or forwarding."""
from pathlib import Path
import os
import pwd
import re
import subprocess
import sys


def check(ok):
    if not ok:
        raise RuntimeError('receiver guard')


def main():
    check(os.getuid()==0 and os.uname().nodename=='lab-control-02' and
          Path('/etc/machine-id').read_text().strip()=='06ad7c7d67d14b999bf0a196f0142435')
    public=sys.stdin.readline().strip()
    check(re.fullmatch('ssh-ed25519 [a-zA-Z0-9+/]{68} lab-edge-certificate-delivery',public))
    home=Path('/var/lib/lab-edge-delivery')
    queue=home/'queue'
    user='lab-edge-delivery'
    command=Path('/opt/lab-edge/receive')
    command_text="""#!/usr/bin/python3 -IB
import os,sys,tempfile
from pathlib import Path
if os.environ.get('SSH_ORIGINAL_COMMAND')!='receive':
    sys.exit(1)
os.umask(0o077)
data=sys.stdin.buffer.read(65536)
if not 0<len(data)<65536:
    sys.exit(2)
with tempfile.NamedTemporaryFile(dir='/var/lib/lab-edge-delivery/queue',delete=False) as f:
    f.write(data)
    os.fchmod(f.fileno(),0o640)
os.replace(f.name,'/var/lib/lab-edge-delivery/queue/pair')
"""
    check(not command.exists() or command.read_text()==command_text)
    command.write_text(command_text)
    command.chmod(0o755)
    try:
        account=pwd.getpwnam(user)
    except KeyError:
        subprocess.run(['useradd','--system','--no-create-home','--home-dir',str(home),
                        '--user-group','--shell',str(command),user],check=True)
        account=pwd.getpwnam(user)
    check(account.pw_dir==str(home) and account.pw_shell==str(command))
    for p in [home,home/'.ssh']:
        p.mkdir(mode=0o755,exist_ok=True)
        check(p.resolve()==p and p.stat().st_uid==0 and not p.stat().st_mode&0o022)
    keys=home/'.ssh/authorized_keys'
    line='from="192.168.1.205",restrict,command="receive" '+public+'\n'
    check(not keys.exists() or keys.read_text()==line)
    keys.write_text(line)
    keys.chmod(0o644)
    queue.mkdir(exist_ok=True)
    check(queue.resolve()==queue)
    os.chown(queue,account.pw_uid,pwd.getpwnam('lab-edge').pw_gid)
    queue.chmod(0o2750)
    service="""[Unit]
Description=Validate the 01 ACME delivery and reload on change
After=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/sbin/runuser -u lab-edge -- /usr/bin/python3 -IB /opt/lab-edge/rotate.py
ExecStart=/usr/bin/systemctl try-restart lab-edge.service
SuccessExitStatus=42
"""
    # Skip restarting Caddy when a valid bundle is unchanged.
    service=service.replace('ExecStart=/usr/bin/systemctl try-restart lab-edge.service',
        'ExecStart=/bin/sh -ec "if test -f /var/lib/lab-edge-tls/changed; then systemctl try-restart lab-edge.service && rm -f /var/lib/lab-edge-tls/changed; fi"')
    script="""import os,runpy,stat
from pathlib import Path
p=Path('/var/lib/lab-edge-delivery/queue/pair')
if not p.exists():
    raise SystemExit(0)
with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
    if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
        raise SystemExit(1)
    runpy.run_path('/opt/lab-edge/edge_tls.py')['receive'](f.read(65536))
"""
    timer="""[Unit]
Description=Apply verified lab certificates
[Timer]
OnBootSec=3min
OnUnitActiveSec=30min
[Install]
WantedBy=timers.target
"""
    for p,text in [(Path('/opt/lab-edge/rotate.py'),script),
                   (Path('/etc/systemd/system/lab-edge-rotate.service'),service),
                   (Path('/etc/systemd/system/lab-edge-rotate.timer'),timer)]:
        check(not p.exists() or p.read_text()==text)
        p.write_text(text)
        p.chmod(0o644)
    (Path('/var/lib/lab-edge-tls')/'changed').unlink(missing_ok=True)
    subprocess.run(['systemctl','daemon-reload'],check=True)
    subprocess.run(['systemctl','enable','--now','lab-edge-rotate.timer'],check=True)


if __name__=='__main__':
    main()

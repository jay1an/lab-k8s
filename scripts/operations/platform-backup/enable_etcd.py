"""Root-only enrollment on lab-control-01. No edits to the live etcd configuration."""
from pathlib import Path
import os
import runpy
import sys

root=Path(__file__).resolve().parent
b=runpy.run_path(str(root/'backup.py'))
require,run,atomic=b['require'],b['run'],b['atomic']
tools=b['TOOLS']
home=b['ETCD_HOME']
system='/usr/bin/systemctl'


def install():
    os.umask(0o077)
    require(os.getuid()==0 and os.uname().nodename=='lab-control-01','Run via sudo on lab-control-01')
    b['check_nas']()
    require((Path('/etc/kubernetes/pki/etcd')/'healthcheck-client.crt').is_file(),'etcd client unavailable')
    for folder in (tools,home):
        b['directory'](folder)
        require(folder.stat().st_uid==0,'untrusted owner')
    binaries=runpy.run_path(str(root/'etcd_tools.py'))['binaries']()
    for name,data in binaries.items():
        atomic(tools/name,data,True)
        (tools/name).chmod(0o700)
    atomic(tools/'backup.py',(root/'backup.py').read_bytes(),True)
    for suffix in ('service','timer'):
        unit='lab-etcd-backup.'+suffix
        dest=Path('/etc/systemd/system')/unit
        data=(root/unit).read_bytes()
        if dest.exists():
            require(b['read'](dest)==data,'existing systemd unit differs')
        else:
            atomic(dest,data)
            dest.chmod(0o644)
    run([system,'daemon-reload'])
    if not (home/'key').exists():
        require(not any((b['BASE']/'lab-etcd-v1').glob('*.aes')),'restore original key first')
        atomic(home/'key',os.urandom(32))
    print('Testing a live snapshot in a separate network namespace ...',flush=True)
    try:
        run([system,'start','lab-etcd-backup.service'],timeout=920)
    except RuntimeError:
        raise RuntimeError('etcd test failed. Check sudo journalctl -u lab-etcd-backup -n 15 --no-pager') from None
    last=b['read'](home/'last-backup',64)
    require(last==b['read'](home/'last-restore',64),'restored snapshot differs')
    print('PASS live etcd NAS snapshot restored, healthy isolated registry',last.decode(),flush=True)
    run([system,'enable','--now','lab-etcd-backup.timer'])
    require(run([system,'is-active','lab-etcd-backup.timer']).strip()==b'active','timer inactive')
    print('PASS daily etcd timer active',flush=True)
    runpy.run_path(str(root/'recovery.py'))['escrow']()
    print('PASS backup enrollment complete. No migration or live restore performed.')


if __name__=='__main__':
    try:
        install()
    except Exception as exc:
        raise SystemExit(str(exc) if isinstance(exc,RuntimeError) else 'Stopped: '+type(exc).__name__) from None

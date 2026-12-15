"""Only synthetic data, no NAS or cluster access."""
from pathlib import Path
import datetime as dt
import os
import tempfile
import time
import subprocess
import runpy
import secrets
from cryptography.exceptions import InvalidTag

base=Path(__file__).resolve().parent
b=runpy.run_path(str(base/'backup.py'))
tools=runpy.run_path(str(base/'etcd_tools.py'))
now=dt.datetime(2026,12,15,12,tzinfo=b['TZ'])
files=[Path((now-dt.timedelta(hours=i*6)).strftime(b['STAMP'])+'.aes') for i in range(4*420)]
pg=b['keep'](files,'pg',now)
assert all(f in pg for f in files[:28]) and files[-1] not in pg
assert len({f.name[:6] for f in pg})==12
assert len({f.name[:8] for f in b['keep'](files[::4],'etcd',now)})==14
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    for tool,raw in tools['binaries']().items():
        (root/tool).write_bytes(raw)
        (root/tool).chmod(0o700)
    key=secrets.token_bytes(32)
    dest=root/'encrypted'
    b['atomic'](dest,b['encrypt'](key,dest.name,b'private'))
    assert b['decrypt'](key,dest)==b'private'
    dest.write_bytes(dest.read_bytes()+b'!')
    try:
        b['decrypt'](key,dest)
        raise AssertionError('not authenticated')
    except InvalidTag:
        pass
    print('PASS retention and encryption')
    endpoint='http://127.0.0.1:42379'
    peer='http://127.0.0.1:42380'
    proc=subprocess.Popen([root/'etcd','--data-dir='+temp+'/fake','--listen-client-urls='+endpoint,
        '--advertise-client-urls='+endpoint,'--listen-peer-urls='+peer,'--initial-advertise-peer-urls='+peer,
        '--initial-cluster=default='+peer,'--log-level=error'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        time.sleep(2)
        assert proc.poll() is None
        cmd=[root/'etcdctl','--endpoints='+endpoint]
        for prefix in ('namespaces','pods','secrets'):
            b['run'](cmd+['put','/registry/'+prefix+'/fixture','fixture'])
        b['run'](cmd+['snapshot','save',root/'snap'])
    finally:
        proc.terminate()
        proc.wait(timeout=12)
    g=b['etcd_check'].__globals__
    g.update(ETCD_HOME=root,TOOLS=root,probe=lambda d,r:b['probe'](d,r,isolate=False))
    b['etcd_restore']((root/'snap').read_bytes())
    print('PASS synthetic snapshot, restore and loopback probe')

"""Retry guard for the specific pre-routing rollback on 2026-12-15."""
import hashlib
import json
import os
from pathlib import Path
import secrets

stamp='20261215T223355033906'
uid='1e05a258-c87b-4057-b079-ae66d2196557'
spec_digest='e5a45f1ae499a96c11bc241021dbaa88e2d2d7c1c2274e7a706c3d10f047b121'


def check(ok,reason):
    if not ok:
        raise RuntimeError(reason)


def standby(k):
    obj=json.loads(k('get','sts','cloud','-o','json'))
    meta=obj['metadata']
    check(meta['uid']==uid and meta['generation']==1 and not meta.get('deletionTimestamp')
          and obj['spec']['replicas']==obj['status']['replicas']==0
          and hashlib.sha256(json.dumps(obj['spec'],sort_keys=True).encode()).hexdigest()==spec_digest,
          'previous 02 workload changed')
    check(not k('get','pods','-o','name'),'unexpected pod before retry')


def preserve(root):
    check(os.geteuid()==0 and os.uname().nodename=='lab-control-02' and
          Path('/etc/machine-id').read_text().strip()=='06ad7c7d67d14b999bf0a196f0142435',
          'unexpected retry host')
    check(root.resolve(strict=True)==root and root.stat().st_uid==root.parent.stat().st_uid==0 and
          not root.parent.stat().st_mode&0o022 and not root.stat().st_mode&0o077,'unsafe retry root')
    app,db=root/'app',root/'db'
    for path,owner in [(app,99),(db,70)]:
        check(path.resolve(strict=True)==path and path.stat().st_uid==owner and not path.is_mount(),
              'state volume changed')
    saved=root.with_name('cloud-state-failed-'+stamp)
    if saved.is_dir() and not saved.is_symlink() and not any(app.iterdir()) and not any(db.iterdir()):
        return
    check(not os.path.lexists(saved) and not root.is_mount() and
          set(root.iterdir())=={app,db},'unexpected previous attempt')
    check((db/'input').stat().st_size==360448 and (db/'data/PG_VERSION').read_text().strip()=='16'
          and not os.path.lexists(db/'data/postmaster.pid')
          and (app/'config/zzzzzz-lab-runtime.config.php').is_file(),'unrecognized offline copy')
    check(not any(str(root) in line for line in Path('/proc/self/mountinfo').read_text().splitlines()),
          'a state volume is still mounted')
    root.rename(saved)
    print('Preserved offline state at',saved,flush=True)


def rehearse(k,seed_spec,transfer,execute,daily,restore):
    daily['b']['check_nas']()
    previous=Path('/var/lib/lab-cloud-switch-cr8hlqdi')
    check(previous.is_dir() and not (previous/'routing').exists() and not (previous/'complete').exists(),
          'prior routing state uncertain')
    source=daily['dest']/stamp/'db.aes'
    check(source.resolve(strict=True)==source and source.stat().st_size==4097163,
          'unexpected retry snapshot')
    dump=daily['b']['decrypt'](daily['derive'](stamp),source)
    name='cloud-replay-'+secrets.token_hex(4)
    pod=seed_spec(name)
    spec=pod['spec']
    spec['containers']=[v for v in spec['containers'] if v['name']=='db']
    spec['volumes']=[v for v in spec['volumes'] if v['name'] in ('db-tmp','socket')]
    spec['volumes'].append({'name':'db','emptyDir':{'medium':'Memory','sizeLimit':'512Mi'}})
    check(all('emptyDir' in v for v in spec['volumes']),'RAM only')
    k('create','-f','-',stdin=json.dumps(pod))
    try:
        k('wait','--for=condition=Ready','pod/'+name,'--timeout=90s')
        transfer(name,dump)
        execute(name,'db',['sh','-ec',restore+'''
psql -XAtw -v ON_ERROR_STOP=1 -d nextcloud -c "$1" >/trial/counts
''','replay',daily['cloud']['sql']],timeout=180)
        counts=daily['cloud']['counts'](execute(name,'db',['cat','/trial/counts']))
        print('PASS prior authenticated dump restored in RAM before freeze',counts,flush=True)
    finally:
        k('delete','pod',name,'--timeout=60s')

"""One anchored pilot volume, same Longhorn backup store as Home, separate membership."""
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
import home_daily as lh
from home_daily import check, get, k

from experiment_backup import JOB, policy


def backup(anchor):
    vols=policy(anchor)
    previous=lh.latest(vols,JOB)
    name=anchor['volume_handle']
    job='exchange-check-'+str(time.time_ns())
    print(k('create','job',job,'--from=cronjob/'+JOB))
    for _ in range(90):
        status=get('job',job)['status']
        check(not any(c['type']=='Failed' and c['status']=='True' for c in status.get('conditions',[])),'backup job failed')
        if status.get('succeeded'):
            current=lh.latest(vols,JOB).get(name)
            if current and current['url']!=previous.get(name,{}).get('url'):
                print('PASS NAS restore point',current['snapshotCreatedAt'],'new bytes',current.get('newlyUploadDataSize'))
                return current
        time.sleep(2)
    raise RuntimeError('backup timeout')


def trial(anchor):
    import exchange_cloud_live as cloud
    import home_restore_test as restore
    cloud.binding()
    cloud.prepare()
    cloud.probe()
    cloud.stage()
    check(restore.get('networkpolicy','isolate-trial')['spec']==dict(podSelector={},policyTypes=['Ingress','Egress']),
          'restore isolation')
    policy(anchor,True)
    saved=[]
    def marker(filename,digest):
        saved.append((filename,digest,backup(anchor)))
    cloud.test(marker)
    (filename,digest,first),=saved
    second=backup(anchor)
    for s,present in [(first,True),(second,False)]:
        reader=f"""
import os, hashlib, stat
p='/restore/files'
assert os.statvfs(p).f_flag & os.ST_RDONLY
assert os.lstat(p).st_uid==os.getuid() and stat.S_IMODE(os.lstat(p).st_mode)==0o700
f=p+'/' + {filename!r}
assert os.path.lexists(f)=={present!r}
if {present!r}:
    with os.fdopen(os.open(f,os.O_RDONLY|os.O_NOFOLLOW),'rb') as stream:
        assert hashlib.sha256(stream.read()).hexdigest()=={digest!r}
print(os.getuid(),'read',int({present!r}),65539*int({present!r}),0)
"""
        restore.restore(s,uid=anchor['binding']['posix_uid'],reader=reader)
    print('PASS two isolated restores: authenticated upload present, then absent')


if __name__=='__main__':
    if sys.argv[1:]==['--trial']:
        from exchange_ready import directory, evidence
        evidence()
        trial(json.loads((directory/'volume.json').read_text()))
    else:
        check(sys.argv[1:]==['--fresh'],'expected --fresh or --trial')
        vols={}
        for name in ('acceptance','r22a','r22b'):
            path=Path(__file__).resolve().parents[2]/'target'/('r50-'+name)/'volume.json'
            vols.update(policy(json.loads(path.read_text())))
        check(len(vols)==3,'missing student volume')
        check(set(lh.latest(vols,JOB))==set(vols),'missing exchange backup within 30h')
        print('PASS three exchange backups fresh')

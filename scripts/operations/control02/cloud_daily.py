"""Root-only cloud backup and security jobs for 01, after the pod handoff."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import runpy
import shutil
import subprocess
import sys

here = Path(__file__).resolve().parent
jobs = runpy.run_path(str(here/'cloud_jobs.py'))
cloud = runpy.run_path(str(here/'cloud_rehearsal.py'))
b, check, run = cloud['b'], cloud['require'], cloud['run']
roots = ('nextcloud-data','archive','inbox','review','manifests')
nas = Path('/mnt/nas/research-archive')
pg = ['-w','-h','/trial/socket','-U','postgres','-d','nextcloud']
query = jobs['db']+['psql','-XAt','-v','ON_ERROR_STOP=1',*pg,'-c']
dest = b['BASE']/'lab-cloud-live-v1'


def derive(stamp):
    master = b['read'](b['ETCD_HOME']/'key',32)
    check(len(master)==32,'missing recovery key')
    return cloud['derive'](master,'live-'+stamp)


def archive(cmd,folder,key,label,output=None):
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as p:
        with p.stdout:
            info=cloud['save'](folder,key,label,p.stdout,limit=99999*cloud['chunk'])
        check(p.wait()==0,'unable to capture '+label)
    if output:
        with output.open('xb') as stream:
            cloud['recover'](folder,key,label,info,stream)
    else:
        with subprocess.Popen(['tar','-tzf','-'],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as proc:
            with proc.stdin:
                cloud['recover'](folder,key,label,info,proc.stdin)
            check(proc.wait()==0,'tar verification failed '+label)
    return info


export_dump="""set -eu
umask 077
file=$(mktemp /trial/cloud-dump.XXXXXXXX)
trap 'rm -f "$file"' EXIT
pg_dump -Fc --lock-wait-timeout=10s "$@" -f "$file"
pg_restore --list "$file" >/dev/null
sha256sum "$file"
cat "$file"
"""


def verified_dump(raw):
    header,separator,dump=raw.partition(b'\n')
    check(separator and header.split()[:1]==[hashlib.sha256(dump).hexdigest().encode()],
          'incomplete database export')
    return dump


def snapshot(html=None,tmp=None):
    b['check_nas']()
    check(all((nas/r).is_dir() and (nas/r).resolve()==nas/r and
              (nas/r).stat().st_dev==dest.parent.stat().st_dev for r in roots),'NAS source drift')
    b['directory'](dest)
    stamp=datetime.datetime.now(b['TZ']).strftime(b['STAMP'])
    folder=dest/stamp
    key=derive(stamp)
    folder.mkdir(mode=0o700)
    print('Encrypted cloud snapshot',stamp,flush=True)
    if html:
        check(html.name=='_data' and html.resolve()==html and (html/'config/config.php').is_file(),
              'unexpected application root')
        auth=cloud['auth']
        raw=run(cloud['source']+['exec psql -XAtw -v ON_ERROR_STOP=1 '+auth+' -c "$1"','check',cloud['sql']])
        dump=run(cloud['source']+['exec pg_dump -Fc -w --lock-wait-timeout=10s '+auth])
        app=['tar','--one-file-system','-czf','-','-C',str(html.parent),'_data']
    else:
        raw=run(query+[cloud['sql']])
        dump=verified_dump(run(jobs['db']+['sh','-ec',export_dump,'backup',*pg]))
        app=jobs['app']+['tar','-czf','-','-C','/var/www/html','.']
    counts=cloud['counts'](raw)
    check(dump.startswith(b'PGDMP') and len(dump)<500*1024**2,'invalid database dump')
    b['atomic'](folder/'db.aes',b['encrypt'](key,'db.aes',dump))
    restored=b['decrypt'](key,folder/'db.aes')
    check(restored==dump,'DB readback failed')
    meta={'stamp':stamp,'frozen':bool(html),'counts':counts}
    meta['app']=archive(app,folder,key,'app',tmp/'app' if html else None)
    meta['files']=archive(['tar','--one-file-system','--acls','--xattrs','--numeric-owner',
                           '-czf','-','-C',str(nas),*roots],folder,key,'files')
    if html:
        return restored,meta
    finish(meta)
    rotate(stamp)


def finish(meta):
    stamp=meta['stamp']
    path=dest/stamp/'manifest.aes'
    key=derive(stamp)
    b['atomic'](path,b['encrypt'](key,path.name,json.dumps(meta).encode()))
    check(json.loads(b['decrypt'](key,path))==meta,'manifest mismatch')
    print('PASS authenticated DB, application and NAS files',stamp,flush=True)


def rotate(stamp):
    # Only remove complete, authenticated daily sets in this dedicated directory.
    daily=[]
    for folder in sorted(dest.iterdir(),reverse=True):
        if not re.fullmatch(r'\d{8}T\d{12}',folder.name) or folder.name>stamp or folder.is_symlink():
            continue
        path=folder/'manifest.aes'
        if not path.is_file():
            continue
        meta=json.loads(b['decrypt'](derive(folder.name),path))
        if meta.get('stamp')==folder.name and meta.get('frozen') is False:
            daily.append(folder)
    for folder in daily[14:]:
        if all(f.is_file() and not f.is_symlink() and
               re.fullmatch(r'(db|manifest|(?:app|files)-\d{5})\.aes',f.name) for f in folder.iterdir()):
            shutil.rmtree(folder)


def security():
    status=json.loads(run(jobs['occ']+['status','--output=json']))
    check(status['installed'] and not status['maintenance'] and not status['needsDbUpgrade'],'cloud unhealthy')
    attempts=int(run(query+['SELECT count(*) FROM public.oc_bruteforce_attempts']))
    logs=run(jobs['kubectl']+['logs','cloud-0','-c','web','--since=168h','--tail=100000'])
    print(datetime.datetime.now(b['TZ']).isoformat(),'version',status['versionstring'],
          'recorded brute force attempts',attempts,'retained 4xx/5xx responses',
          sum(bool(re.match(rb'^[45]\d\d ',line)) for line in logs.splitlines()))
    for key in ['trusted_domains','trusted_proxies','overwriteprotocol','overwritehost']:
        result=subprocess.run(jobs['occ']+['config:system:get',key],capture_output=True,timeout=45)
        print(key,'configured' if result.returncode==0 and result.stdout.strip() else 'unset or unavailable')


if __name__=='__main__':
    check(os.geteuid()==0 and os.uname().nodename=='lab-control-01','unexpected host')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    os.umask(0o077)
    if sys.argv[1:]==['security']:
        security()
    elif sys.argv[1:]==['backup']:
        with open('/run/lock/lab-cloud-backup.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            snapshot()
    else:
        raise SystemExit(2)

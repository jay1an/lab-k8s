"""Read-only evidence check on 01. Does not need the etcd private key."""
import datetime as dt
import json
from pathlib import Path
import runpy
import subprocess
import sys

src=Path(__file__).resolve().parent
b=runpy.run_path(str(src/'backup.py'))
pg=runpy.run_path(str(src/'enable_pg.py'))
home=b['PG_HOME']
require=b['require']


def system(*args):
    return subprocess.run(['/usr/bin/systemctl',*args],capture_output=True,text=True).stdout.strip()


def etcd_evidence(unit, latest):
    # One-shot units may be garbage-collected even while the timer remains active.
    logs=subprocess.check_output(['/usr/bin/journalctl','--no-pager','-u',unit,
                                  '--since','27 hours ago','-n','200','-o','json'],text=True)
    runs={}
    for row in logs.splitlines():
        item=json.loads(row)
        invocation=item.get('_SYSTEMD_INVOCATION_ID')
        if invocation and item.get('_SYSTEMD_UNIT')==unit:
            runs.setdefault(invocation,[]).append(item.get('MESSAGE',''))
    for lines in runs.values():
        if (any(line.startswith('etcd '+latest.name+' NAS authenticated readback ') for line in lines)
                and any(line.startswith('RESTORED etcd isolated endpoint healthy,') for line in lines)
                and 'PASS etcd test' in lines):
            return True
    return False


def check():
    b['check_nas']()
    require(system('is-active','cron')=='active','cron inactive')
    cron=pg['cron']().splitlines()
    require(all(cron.count(job)==1 for job in pg['jobs']),'PG schedule mismatch')
    require((home/'backup.py').read_bytes()==(src/'backup.py').read_bytes(),'PG deployment drift')
    now=dt.datetime.now(b['TZ'])
    for kind in ('pg','etcd'):
        folder=b['BASE']/('lab-'+kind+'-v1')
        require(folder.is_dir(),kind+' not yet enrolled')
        latest=max(folder.glob('*.aes'),default=None)
        require(latest and latest.is_file() and not latest.is_symlink(),kind+' snapshot missing')
        stamp=dt.datetime.strptime(latest.stem,b['STAMP']).replace(tzinfo=b['TZ'])
        age=(now-stamp).total_seconds()
        require(0<=age<(7 if kind=='pg' else 26)*3600,kind+' stale backup')
        if kind=='pg':
            require((home/'last-backup').read_text()==latest.name,'PG incomplete')
            b['pg_parts'](b['decrypt'](b['read'](home/'key',32),latest))
            restored=(home/'last-restore').read_text()
            last=dt.datetime.strptime(Path(restored).stem,b['STAMP']).replace(tzinfo=b['TZ'])
            require(0<=(now-last).total_seconds()<8*86400,'PG restore check overdue')
            print('PG isolated restore snapshot',restored)
        else:
            require(system('is-enabled','lab-etcd-backup.timer')=='enabled' and
                    system('is-active','lab-etcd-backup.timer')=='active','etcd timer missing')
            unit='lab-etcd-backup.service'
            require(system('show',unit,'-p','Result','--value')=='success','etcd job failed')
            require(etcd_evidence(unit,latest),'no successful isolated restore for this NAS snapshot in journal')
            require(any(b['BASE'].glob('lab-keyset-*.enc')),'encrypted recovery keyset missing')
        print(kind,'NAS latest SGT',stamp.isoformat(timespec='seconds'))
    print('Schedule and freshness checks passed. Confirm keyset recovery and service logs separately.')


if __name__=='__main__':
    try:
        check()
    except Exception as exc:
        sys.exit('NOT READY: '+(str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__))

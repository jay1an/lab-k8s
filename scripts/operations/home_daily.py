"""Daily Longhorn backups for bound Coder home claims only."""
import json
import re
import subprocess
import sys

NS = 'longhorn-system'
JOB = 'coder-home-daily'
LABEL = 'recurring-job-group.longhorn.io/coder-home'
SPEC = dict(name=JOB, groups=['coder-home'], cron='5 18 * * *',
            task='backup-force-create', retain=7, retentionPolicy='count-based',
            concurrency=1, labels={'lab.example/purpose':'coder-home-daily'})


def k(*args, obj=None):
    return subprocess.check_output(['kubectl', '-n', NS, *args], text=True,
                                   input=json.dumps(obj) if obj else None, timeout=60)


def get(kind, *name):
    return json.loads(k('get', kind, *name, '-o','json'))


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def homes():
    target = get('backuptargets.longhorn.io','nas-main')
    check(target['status']['available'] and target['spec']['backupTargetURL'].split('?')[0]
          == 'nfs://192.168.1.201:/nas/longhorn-backup', 'NAS target')
    check(get('settings.longhorn.io','allow-recurring-job-while-volume-detached')['value']=='true','detached')
    volumes = {v['metadata']['name']:v for v in get('volumes.longhorn.io')['items']}
    result = {}
    for pv in get('pv')['items']:
        spec = pv['spec']
        ref = spec.get('claimRef',{})
        ns = ref.get('namespace','')
        if not ns.startswith('coder-u-') or spec.get('storageClassName')!='lab-home-longhorn':
            continue
        if pv['status']['phase']!='Bound':
            continue
        check(re.fullmatch(r'coder-u-[0-9a-f-]{36}',ns) and
              ref['name']=='home-'+ns[8:].replace('-','') and
              spec['csi']['driver']=='driver.longhorn.io', 'home binding')
        name = spec['csi']['volumeHandle']
        vol = volumes[name]
        status = vol['status']['kubernetesStatus']
        check(status['pvName']==pv['metadata']['name'] and status['namespace']==ns and
              status['pvcName']==ref['name'] and vol['spec']['backupTargetName']=='nas-main', 'volume binding')
        result[name]=vol
    check(result and all(n in result or v['metadata']['labels'].get(LABEL)!='enabled'
                         for n,v in volumes.items()), 'unexpected members')
    return result


def enable(apply):
    volumes = homes()
    print('Bound homes',len(volumes),flush=True)
    jobs = [j for j in get('recurringjobs.longhorn.io')['items'] if j['metadata']['name']==JOB]
    if not jobs:
        check(apply, 'daily policy missing')
        k('create','-f','-',obj=dict(apiVersion='longhorn.io/v1beta2',kind='RecurringJob',
          metadata={'name':JOB,'namespace':NS},spec=SPEC))
    job=get('recurringjobs.longhorn.io',JOB)
    if apply and job['spec'].get('retain')==14 and all(
            job['spec'].get(a)==b for a,b in SPEC.items() if a!='retain'):
        k('patch','recurringjobs.longhorn.io',JOB,'--type=json','-p',json.dumps([
            dict(op='test',path='/metadata/uid',value=job['metadata']['uid']),
            dict(op='test',path='/spec',value=job['spec']),
            dict(op='replace',path='/spec/retain',value=SPEC['retain'])]))
        job=get('recurringjobs.longhorn.io',JOB)
    check(all(job['spec'].get(a)==b for a,b in SPEC.items()), 'unexpected backup policy')
    for name,v in volumes.items():
        if v['metadata']['labels'].get(LABEL)!='enabled':
            if not apply:
                raise RuntimeError('unprotected home')
            k('label','volumes.longhorn.io',name,LABEL+'=enabled',
              '--resource-version='+v['metadata']['resourceVersion'])
    print('Policy ready')


    cron=get('cronjob',JOB)['spec']
    check(cron['schedule']==SPEC['cron'] and not cron.get('suspend'), 'schedule inactive')
    return volumes


def latest(volumes, job=JOB):
    from datetime import datetime, timezone
    result = {}
    for b in get('backups.longhorn.io')['items']:
        s = b.get('status', {})
        v = s.get('volumeName')
        if (s.get('state') != 'Completed' or v not in volumes or
                (s.get('labels') or {}).get('RecurringJob') != job):
            continue
        name = b['metadata']['name']
        check(s['backupTargetName']=='nas-main' and s['volumeSize']==volumes[v]['spec']['size']
              and s['url']==f'nfs://192.168.1.201:/nas/longhorn-backup?backup={name}&volume={v}'
              and s['progress']==100, 'backup mismatch')
        hours = (datetime.now(timezone.utc)-datetime.fromisoformat(s['snapshotCreatedAt'])).total_seconds()/3600
        if 0 <= hours < 30 and (v not in result or s['snapshotCreatedAt']>result[v]['snapshotCreatedAt']):
            result[v]=s
    return result


if __name__=='__main__':
    import argparse
    import syslog

    parser=argparse.ArgumentParser()
    parser.add_argument('--enable',action='store_true')
    parser.add_argument('--fresh',action='store_true')
    args=parser.parse_args()
    try:
        volumes=enable(args.enable)
        if args.fresh:
            missing=sorted(set(volumes)-set(latest(volumes)))
            check(not missing,'missing valid daily backup within 30h '+','.join(missing))
            print('PASS all homes backed up within 30h')
    except Exception as exc:
        syslog.openlog('coder-home-daily')
        syslog.syslog(syslog.LOG_ERR,str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__)
        raise

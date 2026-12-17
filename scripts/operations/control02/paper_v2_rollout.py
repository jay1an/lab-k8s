"""Attach R46 read-only mounts to the existing 02 singleton, retaining the previous template."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time

here = Path(__file__).resolve().parent
r = runpy.run_path(str(here/'paper_v2_rehearse.py'))
mount, plan, k, check = (r[n] for n in ('mount','plan','k','check'))


def get(name):
    return json.loads(k('get',name,'-o','json'))


def guard():
    r['verify_units']()
    for unit in ('lab-paper-v2','lab-paper-v2-audit','research-archive-backup'):
        subprocess.run(['systemctl','is-active','--quiet',unit+'.timer'],check=True)
        check(subprocess.check_output(['systemctl','show','-p','Result','--value',unit+'.service']).strip()
              == b'success', 'job failed')
    check(get('pvc/'+plan['claim'])['status']['phase']=='Bound','missing archive')
    config=list(plan['resources']())[-1]
    actual=get('configmap/'+config['metadata']['name'])
    check(actual['immutable'] and actual['data']==config['data'],'config drift')
    return config['metadata']['name']


def app(*args):
    return k('exec','cloud-0','-c','app','--',*args)


def healthy():
    info=json.loads(app('php','occ','status','--output=json'))
    check(info['installed'] and not info['maintenance'] and not info['needsDbUpgrade']
          and info['versionstring']=='34.0.6','Nextcloud unavailable')
    check(get('pod/cloud-0')['spec']['nodeName']=='lab-control-02','node changed')
    subprocess.run(['curl','--noproxy','*','-fsS','--retry','8','--retry-connrefused','--retry-delay','2','--max-time','10','-o','/dev/null',
                    'https://cloud.lab.apple1ab.site/status.php'],check=True)


def recreate(previous):
    pod=get('pod/cloud-0')
    if pod['metadata']['uid']==previous and not pod['metadata'].get('deletionTimestamp'):
        k('delete','pod/cloud-0','--wait=false')
    for _ in range(110):
        raw=k('get','pod/cloud-0','-o','json','--ignore-not-found')
        if raw and json.loads(raw)['metadata']['uid']!=previous:
            break
        time.sleep(1)
    else:
        raise RuntimeError('waiting for replacement cloud-0')
    k('wait','--for=condition=Ready','pod/cloud-0','--timeout=180s')
    healthy()


def rollout(apply):
    config=guard()
    healthy()
    sts=get('sts/cloud')
    pod=get('pod/cloud-0')
    check(pod['metadata']['labels']['controller-revision-hash']==sts['status']['updateRevision']
          =='cloud-6567995bc6','unexpected baseline')
    old=sts['spec']['template']
    app('sh','-ec','test -w /archive-store/nextcloud-data/lab_papers_v2/queue && test ! -e custom_apps/portal_link')
    check(app('php','occ','config:app:get','lab_papers','enabled')=='yes','R45 inactive')
    changes=plan['patch'](sts,config)
    args=['patch','sts/cloud','--type=json','-p',json.dumps(changes),'-o','json']
    new=json.loads(k(*args,'--dry-run=server'))['spec']['template']
    reverse=[dict(op='test',path='/spec/template',value=new),dict(op='replace',path='/spec/template',value=old)]
    print('PASS R45 baseline and new template validation',flush=True)
    if not apply:
        return
    folder=Path(tempfile.mkdtemp(prefix='r46-rollback.',dir=here.parents[2]/'target'))
    (folder/'mount-reverse.json').write_text(json.dumps(reverse))
    print('Private rollback directory',folder,flush=True)
    try:
        check(json.loads(k(*args))['spec']['template']==new,'template changed')
        recreate(pod['metadata']['uid'])
        mount['inspect']('cloud-0','app')
        subprocess.run([sys.executable,'-IB',str(here/'paper_verify.py'),'--live'],check=True,timeout=125)
    except BaseException:
        if get('sts/cloud')['spec']['template']==new:
            rev=get('pod/cloud-0')['metadata']['uid']
            k('patch','sts/cloud','--type=json','-p',json.dumps(reverse))
            if rev != pod['metadata']['uid']:
                recreate(rev)
            print('Restored previous template on unchanged data volumes',flush=True)
        raise
    print('PASS read-only mount rollout. R45 still active.')


if __name__=='__main__':
    check(sys.argv[1:] in (['--check'],['--apply']),'choose --check or --apply')
    rollout(sys.argv[1]=='--apply')

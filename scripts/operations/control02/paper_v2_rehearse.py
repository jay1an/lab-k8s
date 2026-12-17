"""Restore the R45 daily backup into disposable RAM, exercise R46, then start empty receivers."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import shutil
import subprocess
import sys

here = Path(__file__).resolve().parent
restore = runpy.run_path(str(here/'cloud_live_verify.py'))
stage = runpy.run_path(str(here/'paper_v2_stage.py'))
mount = runpy.run_path(str(here/'paper_v2_mount.py'))
plan, k, check = (mount[n] for n in ('plan','k','check'))
probe = plan['probe']
old = {
    'appinfo/info.xml':'b8842950ee23ec5f7c2be60ed9015aa09a53e6ae30b771569c94e4ef25743379',
    'appinfo/routes.php':'cf143b08a48031ff7da8a94e0e0c599367742a3273cdc53533af766556e2216e',
    'lib/Controller/PageController.php':'4c1fa0745400e376be4275edcbdf57631035591f969a61c3f302e6c946b7955e',
    'templates/index.php':'defd1a6f5e6c5145b50bfc0da46358ca1083e357f19af53077807220b399d530',
}
base = '/archive-store/nextcloud-data/lab_papers_v2'
settings = dict(v2_root=base, v2_queue_root=base+'/queue', v2_archive_root='/paper-archive-v2',
                v2_receipt_root='/paper-archive-v2/receipts', v2_failure_root='/paper-archive-v2/failures',
                v2_bundle_command='/usr/bin/python3 -IB /opt/lab-papers/paper_v2_runtime.py bundle',
                admin_group='lab-papers-admins',provider_id='1')


def overlay(custom):
    papers = custom/'lab_papers'
    check(custom.resolve()==custom and papers.resolve()==papers and not os.path.lexists(custom/'portal_link'),
          'unexpected app roots')
    check(not any(p.is_symlink() for p in papers.rglob('*')), 'unsafe old tree')
    hashes = {str(p.relative_to(papers)):hashlib.sha256(p.read_bytes()).hexdigest()
              for p in papers.rglob('*') if p.is_file()}
    check(hashes==old, 'old app changed')
    for source, rel in probe['apps']():
        path = custom/rel
        path.parent.mkdir(parents=True,exist_ok=True)
        check(path.resolve()==path, 'unsafe candidate target')
        if path.exists():
            check(path.stat().st_nlink==1, 'shared target')
        shutil.copyfile(source,path)


def check_page(fetch, token):
    status, _, page = fetch('/apps/lab_papers/')
    check(status==200 and b'lab-papers-r46' in page,'workspace unavailable')
    status, _, raw = fetch('/apps/lab_papers/api/v2/me',headers={'requesttoken':token})
    check(status==200,'profile unavailable')
    data = json.loads(raw)['data']
    p = data['profile']
    check(p['active'] and p['student'] and p['named'] and not p['admin'] and not p['teacher']
          and data['capabilities']['create'] and not data['capabilities']['export'], 'bad student profile')
    check(fetch('/apps/lab_papers/legacy')[0]==200,'legacy view missing')
    status, location, _ = fetch('/apps/portal_link/')
    check(status in (302,303) and location=='https://coder.lab.apple1ab.site/lab/', 'portal redirect')
    print('PASS R46 OIDC student, legacy view, portal link. Advisors:',len(data['advisors']),flush=True)


def candidate(tmp, options):
    check(tmp.parent==Path('/dev/shm'), 'RAM required')
    overlay(tmp/'_data/custom_apps')
    old_prepare, before = options['prepare'], options['before_start']
    def prepare(pod):
        old_prepare(pod)
        pod['metadata']['labels']['paper-trial']=tag
        spec=pod['spec']
        spec['hostAliases']=[dict(ip='192.168.1.206',hostnames=['idp.lab.apple1ab.site'])]
        role, = [r for r in spec['containers'] if r['name']=='app']
        config=list(plan['resources']())[-1]['metadata']['name']
        changes=plan['patch'](json.loads(k('get','sts/cloud','-o','json')),config)
        for op in changes[1:]:
            (spec['volumes'] if '/volumes/' in op['path'] else role['volumeMounts']).append(op['value'])
    def configure(name):
        check(name.startswith('cloud-kube-'), 'isolated pod required')
        before(name)
        mount['inspect'](name,'app')
        def occ(*args):
            return restore['t']['execute'](name,'app',['php','/var/www/html/occ',*args])
        occ('app:disable','lab_papers')
        occ('app:enable','lab_papers')
        occ('app:enable','portal_link')
        for key,value in {**settings,'v2_enabled':'true'}.items():
            occ('config:app:set','lab_papers',key,'--value='+value)
        print('PASS candidate configured only on RAM restore',flush=True)
    options.update(prepare=prepare,before_start=configure,upload=check_page)


def verify_units():
    for src, rel in probe['runtime']():
        target=stage['HOME']/rel
        check(target.resolve()==target and target.stat().st_uid==0 and target.read_bytes()==src.read_bytes(),
              'runtime drift')
    for name, body in stage['units']():
        unit=stage['UNITS']/name
        check(unit.resolve()==unit and unit.stat().st_uid==0 and unit.read_text()==body,
              'unit drift')
        check(not subprocess.check_output(['systemctl','show','-p','DropInPaths','--value',name]).strip(),
              'unexpected override')


def start():
    verify_units()
    subprocess.run([*stage['RUN'],'prepare'],cwd='/',check=True)
    names=['lab-paper-v2','lab-paper-v2-audit']
    for n in names:
        subprocess.run(['systemctl','start',n+'.service'],check=True)
        check(subprocess.check_output(['systemctl','show','-p','Result','--value',n+'.service']).strip()
              == b'success','job failed')
    timers=[n+'.timer' for n in names]
    subprocess.run(['systemctl','enable','--now',*timers],check=True)
    for timer in timers:
        subprocess.run(['systemctl','is-active','--quiet',timer],check=True)
    print('PASS R46 receiver and audit timers active. Production Nextcloud unchanged.')


if __name__=='__main__':
    check(os.getuid()==0 and os.uname().nodename=='lab-control-01' and sys.argv[1:]==['--prepare'],
          'use sudo on 01 with --prepare')
    os.environ['KUBECONFIG']='/etc/kubernetes/admin.conf'
    verify_units()
    tag='r46-'+secrets.token_hex(5)
    policy=dict(apiVersion='networking.k8s.io/v1',kind='NetworkPolicy',metadata=dict(name=tag),
                spec=dict(podSelector=dict(matchLabels={'paper-trial':tag,'app':'cloud-kube-trial'}),
                          policyTypes=['Egress'],egress=[{'to':[{'ipBlock':{'cidr':'192.168.1.206/32'}}],
                                                         'ports':[{'protocol':'TCP','port':443}]}]))
    dest=restore['daily']['dest']
    stamp=max(p.name for p in dest.iterdir() if re.fullmatch(r'\d{8}T\d{12}',p.name)
              and (p/'manifest.aes').is_file() and not p.is_symlink())
    k('create','-f','-',stdin=json.dumps(policy))
    try:
        restore['verify'](stamp,candidate)
    finally:
        k('delete','networkpolicy',tag,'--timeout=30s')
    start()

"""Stage the reviewed private R57 application; preserve the active R55 catalogue."""
from pathlib import Path
import json
import subprocess
import sys

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import template as tpl
sys.path[:0]=[str(here.parent),str(here.parent/'r55')]
from release_bundle import Release,current,deploy,k,require
import catalog
import review
from review import p

app='lab-policy'
annotation='lab.example/binary-sha256'


def plan():
    before=current(app,app)
    c,=before['spec']['containers']
    require(c['image']==catalog.new and before['spec']['nodeSelector']=={'kubernetes.io/hostname':'lab-control-02'}
            and before['spec'].get('automountServiceAccountToken') is False,'unexpected Policy deployment')
    require(before['spec']['volumes'][0]['name']=='workspace-images-7002ba266469','wrong catalog')
    v=before['metadata']['annotations'].get(annotation)
    require(v in (None,tpl.policy_sha),'different release')
    pack=Release(app,app,tpl.compiled('lab-policy'),tpl.policy_sha)
    after=pack.template(before)
    pod=after['spec']
    env=pod['containers'][0]['env']
    expected={'LAB_POLICY_PERSONAL_IMAGES_ENABLED':'true','LAB_POLICY_PERSONAL_IMAGE_PILOT_OWNER':tpl.owner}
    prior={r['name']:r.get('value') for r in env if r['name'].startswith('LAB_POLICY_PERSONAL_IMAGE')}
    require(prior==(expected if v else {}),'unrecognized personal image configuration')
    if not v:
        env.extend(dict(name=name,value=value) for name,value in expected.items())
    return pack,before,after


def check_catalog():
    live=catalog.catalog()
    verified=json.loads(k('-n',app,'get','cm','workspace-images-7002ba266469','-o','json'))
    require(live==json.loads(verified['data']['images.json']) and verified['immutable'],'unverified template catalog')
    catalog.verify(live)


def owner():
    with p.w.login(p.w.a) as s:
        require(p.w.read(s)['status']=='stopped','student QA workspace is active')
        require(p.w.b['coder_uuid']==tpl.owner and tpl.owner==p.w.a['coder_user_id'],'wrong pilot')


def verify():
    check_catalog()
    for account,enabled,admin in [(p.w.a,True,False)]+[(a,False,a['username']=='r8-admin')
                for a,_ in p.identity.cloud['accounts']() if a['username'] in ('r8-admin','r22b')]:
        with p.w.login(account) as s:
            flags=p.identity.api(s,p.platform+'/personal-images/capabilities')
            require(flags.get('enabled') is enabled and flags.get('private_only') and flags.get('cpu_only')
                 and flags.get('upload_enabled') is False and flags['review_enabled'] is admin,'pilot scope')
            res=s.get(p.identity.base+p.platform+'/personal-images',timeout=10,allow_redirects=False)
            require(res.status_code==(200 if enabled else 403),'scope status')
            if enabled:
                require(all(i['id']==review.IMAGE and i['visibility']=='private' for i in res.json()['items']),'unrelated image')
            print('PASS',account['username'],'private catalog',enabled,'review',admin)


def main(mode):
    require(mode in ('--check','--stage','--release','--verify'),'unknown mode')
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','wrong context')
    require(tpl.checked_version(tpl.build()),'missing template')
    if mode=='--verify':
        if any(e['name']=='LAB_POLICY_PERSONAL_IMAGE_PILOT_VERSION'
               for e in current(app,app)['spec']['containers'][0]['env']):
            sys.path.insert(0,str(here))
            import pin
            return pin.verify()
        return verify()
    owner()
    check_catalog()
    pack,before,after=plan()
    if before['metadata']['annotations'].get(annotation)==tpl.policy_sha:
        verify()
        return
    pack.install(dry=mode=='--check')
    deploy(app,app,before,after,verify,dry=True)
    if mode in ('--stage','--release'):
        pack.smoke(after,['/bin/sh','-ec', '''output=$(/opt/lab-release/app 2>&1) && exit 1
case "$output" in *"LAB_POLICY_DATABASE_URL is required"*) exit 0;; *) exit 1;; esac'''])
    if mode=='--release':
        subprocess.run([sys.executable,'-IB',here.parent/'platform-backup/check.py'],check=True)
        sql=tpl.t.trial_support.sql
        row=sql('SELECT max(version), EXISTS(SELECT 1 FROM subjects WHERE coder_user_id=\''+
                tpl.owner+'\' AND status=\'active\') FROM schema_migrations;')
        require(row.strip() in ('32|t','33|t'),'unexpected schema version or pilot owner')
        deploy(app,app,before,after,verify)
        print('PASS R57 CPU scope. No activation or personal metadata copied.')


if __name__=='__main__':
    main(sys.argv[1] if len(sys.argv)==2 else '')

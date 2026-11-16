#!/usr/bin/env python3
"""Offline coordinator acceptance probes. Synthetic inputs only; never applies manifests."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
import yaml

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'target/review-round8'/('inputs-'+uuid.uuid4().hex[:8])
OUT.mkdir(parents=True,mode=0o700)
os.umask(0o077)
ROWS=[]

def write(name,data):
    path=OUT/name
    path.write_text(yaml.safe_dump(data,sort_keys=False) if path.suffix in ('.yaml','.yml') else json.dumps(data,indent=2))
    return path

def run(name,args):
    p=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,timeout=30)
    (OUT/(name+'.stdout')).write_text(p.stdout)
    (OUT/(name+'.stderr')).write_text(p.stderr)
    return p

def record(name,ok,actual,expected):
    row={'name':name,'passed':ok,'actual':actual,'expected':expected}
    ROWS.append(row);print(json.dumps(row),flush=True)

def config_case(name,cfg,accepted):
    path=write(name+'.yaml',cfg)
    p=run(name,[sys.executable,'deploy/candidate-config/cluster_inputs.py',str(path),'--check'])
    record(name,(p.returncode==0)==accepted,{'exit':p.returncode},'accept' if accepted else 'reject')

cfg=yaml.safe_load((ROOT/'deploy/candidate-config/cluster-candidate.example.yaml').read_text())
p=run('phase-a',[sys.executable,'deploy/candidate-config/cluster_inputs.py','deploy/candidate-config/cluster-candidate.example.yaml','--render',str(OUT/'phase-a')])
record('phase-a-blocked',p.returncode==2,{'exit':p.returncode},'blocked exit 2')
owners=[str(uuid.uuid4()),str(uuid.uuid4())];tid=str(uuid.uuid4());version=str(uuid.uuid4())
for ident,owner in zip(cfg['identities'],owners):ident['coder_user_id']=owner
cfg['identity_evidence']={'verified':True,'verification_ref':'coordinator-local-fixture'}
cfg['templates']={tid:{'pool':'cpu','version_id':version,'allowed_member_roles':['member'],
                       'editable_by_members':False,'helper':'lab-policy-helper','admission':'required'}}
valid=write('phase-b.yaml',cfg)
config_case('phase-b-valid-synthetic',cfg,True)
ids_only=copy.deepcopy(cfg);ids_only['templates']={}
ids_only_path=write('identities-before-template.yaml',ids_only)
ids_only_out=OUT/'identities-before-template'
p=run('identities-before-template',[sys.executable,'deploy/candidate-config/cluster_inputs.py',str(ids_only_path),'--render',str(ids_only_out)])
record('identities-can-feed-home-before-template-publication',
       p.returncode in (0,2) and (ids_only_out/'w1_inputs.json').exists() and (ids_only_out/'w3_inputs.json').exists(),
       {'exit':p.returncode,'home_handoff_exists':(ids_only_out/'w1_inputs.json').exists()},
       'verified identities can feed Home/admission before template publication')
for name,mutate in [
    ('callback-different-origin',lambda c:c['idp'].update(redirect_uri='https://other.lab.invalid/api/v2/users/oidc/callback')),
    ('issuer-userinfo',lambda c:c['idp'].update(issuer='https://review:review@idp-candidate.lab.internal/realms/lab-candidate')),
    ('extra-unregistered-origin',lambda c:c['policy']['allowed_origins'].append('https://other.lab.invalid')),
    ('template-excludes-members',lambda c:c['templates'][tid].update(allowed_member_roles=['owner'])),
    ('unescaped-seed-username',lambda c:c['identities'][0].update(username="review'quote")),
]:
    changed=copy.deepcopy(cfg);mutate(changed);config_case(name,changed,False)

observation={'workspace_id':str(uuid.uuid4()),'owner_id':owners[0],'template_id':tid,'template_version_id':version,
             'build_id':str(uuid.uuid4()),'build_status':'succeeded','trusted_user_labels':False,
             'source':{'coder_api':True,'policy_db':True,'captured_at':'2026-11-16T10:40:00Z'}}
observation['binding']={'workspace_id':observation['workspace_id'],'coder_user_id':owners[0],
                        'template_id':tid,'template_version_id':version,'build_id':observation['build_id'],
                        'namespace':'coder-u-'+owners[0]}
for name,obs,accepted in [
    ('registration-valid',copy.deepcopy(observation),True),
    ('registration-missing-workspace',copy.deepcopy(observation),False),
    ('registration-mismatched-build',copy.deepcopy(observation),False),
]:
    if name=='registration-missing-workspace':obs.pop('workspace_id');obs['binding'].pop('workspace_id')
    if name=='registration-mismatched-build':obs['binding']['build_id']=str(uuid.uuid4())
    path=write(name+'.json',obs)
    p=run(name,[sys.executable,'deploy/candidate-config/registration_check.py',str(valid),str(path)])
    record(name,(p.returncode==0)==accepted,{'exit':p.returncode},'accept' if accepted else 'reject')

docs=list(yaml.safe_load_all((ROOT/'services/lab-policy/deploy/lab-policy.yaml').read_text()))
container=next(d for d in docs if d and d['kind']=='Deployment')['spec']['template']['spec']['containers'][0]
container['image']='review.invalid/lab-policy@sha256:'+'a'*64  # Syntax fixture; never a real image claim.
container['env']=[e for e in container.get('env',[]) if e['name']!='LAB_POLICY_DATABASE_URL']
manifest=OUT/'synthetic-digest-only.yaml';manifest.write_text(yaml.safe_dump_all(docs,sort_keys=False))
p=run('deployment-missing-secrets',[sys.executable,'deploy/candidate-config/audit_deploy.py','--manifest',str(manifest)])
record('deployment-missing-secrets',p.returncode!=0,{'exit':p.returncode},'reject missing DSN/tokens despite digest syntax')

base=OUT/'runtime-base.yaml'
p=run('kustomize',['kubectl','kustomize','deploy/lab-runtime']);base.write_text(p.stdout)
record('runtime-kustomize',p.returncode==0,{'exit':p.returncode},'render offline')
for name,ids,accepted in [('scope-none',[],False),('scope-one',owners[:1],False),('scope-two',owners,True),
                          ('scope-three',owners+[str(uuid.uuid4())],False),('scope-duplicate',[owners[0],owners[0]],False)]:
    out=OUT/name;args=['sh','deploy/lab-runtime/render-pilot.sh','--stage','full','--out',str(out)]
    for owner in ids:args+=['--owner-uuid',owner]
    p=run(name,args)
    record(name,(p.returncode==0)==accepted,{'exit':p.returncode},'accept' if accepted else 'reject')

pilot=OUT/'scope-two'
for name,mutation in [('invariants-valid',None),('invariants-wide-vap','wide'),('invariants-no-vap','remove')]:
    dest=OUT/name;dest.mkdir()
    policies=list(yaml.safe_load_all((pilot/'pilot-bundle.yaml').read_text()))
    if mutation=='wide':
        for policy in policies:
            if policy['kind']=='ValidatingAdmissionPolicy':
                policy['spec']['matchConstraints']['namespaceSelector']['matchExpressions']=[{'key':'lab.example/owner-id','operator':'Exists'}]
    if mutation=='remove':policies=[d for d in policies if d['kind']!='ValidatingAdmissionPolicy']
    bundle=dest/'bundle.yaml';bundle.write_text(yaml.safe_dump_all(policies,sort_keys=False))
    args=['sh','deploy/lab-runtime/validate-pilot-bundle.sh','--bundle',str(bundle),'--stage','full']
    for owner in owners:args+=['--owner-uuid',owner]
    p=run(name,args)
    record(name,(p.returncode==0)==(mutation is None),{'exit':p.returncode},'accept' if mutation is None else 'reject')

summary={'passed':sum(r['passed'] for r in ROWS),'failed':sum(not r['passed'] for r in ROWS),
         'real_cluster_write':False,'real_identity_used':False,'rows':ROWS}
(OUT/'review.json').write_text(json.dumps(summary,indent=2))
print(json.dumps({'out':str(OUT),'passed':summary['passed'],'failed':summary['failed']}))
sys.exit(1 if summary['failed'] else 0)

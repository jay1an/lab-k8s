#!/usr/bin/env python3
"""Additional R8F cross-component readiness checks; offline synthetic inputs only."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
import yaml

ROOT=Path(__file__).resolve().parents[2]
os.umask(0o077)
OUT=ROOT/'target/review-round8f'/('readiness-'+uuid.uuid4().hex[:8]);OUT.mkdir(parents=True,mode=0o700)
ROWS=[]

def run(name,args):
    p=subprocess.run(args,cwd=ROOT,text=True,capture_output=True,timeout=30)
    (OUT/(name+'.stdout')).write_text(p.stdout);(OUT/(name+'.stderr')).write_text(p.stderr)
    return p

def record(name,passed,actual,expected):
    row={'name':name,'passed':passed,'actual':actual,'expected':expected};ROWS.append(row);print(json.dumps(row),flush=True)

def write(name,obj):
    path=OUT/name;path.write_text(json.dumps(obj,indent=2) if path.suffix=='.json' else yaml.safe_dump(obj,sort_keys=False));return path

homes=json.loads((ROOT/'deploy/platform/new-pilot/candidate.executable.example.json').read_text())
for name,mutate,accepted in [
    ('home-valid-schema-fixture',None,True),
    ('home-awaiting-registry-not-executable','registry',False),
    ('home-database-pv-collision','pv',False),
    ('home-noncanonical-path','path',False),
    ('home-unsafe-database-name','db',False),
]:
    data=copy.deepcopy(homes)
    if mutate=='registry':
        for user in data['users']:user['registry_status']='AWAITING_ROOT_READBACK'
    if mutate=='pv':data['reserved']['pv_names'].append('candidate-pg-data')
    if mutate=='path':data['storage']['root']='/data/lab-storage-pilot-r8/../../lab-platform'
    if mutate=='db':data['databases']['coder']='invalid-name; SELECT 1; --'
    src=write(name+'.json',data);out=OUT/(name+'-out.json')
    p=run(name,[sys.executable,'deploy/platform/new-pilot/render_candidate.py','--inputs',str(src),'--output',str(out)])
    executable=out.exists() and json.loads(out.read_text()).get('executable') is True
    record(name,(p.returncode==0 and executable)==accepted,{'exit':p.returncode,'executable':executable},'accept' if accepted else 'reject executable render')
    if name=='home-valid-schema-fixture' and executable:
        sys.path.insert(0,str(ROOT/'scripts/storage'))
        from storage import config
        try:config(json.loads(out.read_text())['storageConfig']);valid=True
        except ValueError:valid=False
        record('home-output-consumable-by-existing-storage',valid,{'storage_config_valid':valid},'existing storage schema accepts output')

cfg=yaml.safe_load((ROOT/'deploy/candidate-config/cluster-candidate.example.yaml').read_text())
owners=[str(uuid.uuid4()),str(uuid.uuid4())]
for i,owner in zip(cfg['identities'],owners):i['coder_user_id']=owner
cfg['identity_evidence']={'verified':True,'verification_ref':'local-review-only'}
tid,version=str(uuid.uuid4()),str(uuid.uuid4())
cfg['templates']={tid:{'pool':'cpu','version_id':version,'allowed_member_roles':['member'],'editable_by_members':False,
                       'helper':'lab-policy-helper','admission':'required','publish':False}}
src=write('unpublished-template.yaml',cfg);out=OUT/'unpublished-template'
p=run('unpublished-template',[sys.executable,'deploy/candidate-config/cluster_inputs.py',str(src),'--render',str(out)])
w1=json.loads((out/'w1_inputs.json').read_text())
record('unpublished-template-does-not-enable-members',w1['stages'].get('member_start_enabled') is False,
       {'member_start_enabled':w1['stages'].get('member_start_enabled'),'template_published':w1['stages'].get('template_published')},'publish:false remains blocked')
seed=(out/'seed.sql').read_text()
initial_zero=all(f"{i['quotas']['cpu_millicores']}, {i['quotas']['memory_bytes']}" not in seed for i in cfg['identities'])
record('initial-seed-keeps-compute-budget-zero',initial_zero,{'writes_requested_positive_budget':not initial_zero},'initial infrastructure stage seeds zero compute budget')

admit=OUT/'admission'
args=['sh','deploy/lab-runtime/render-pilot.sh','--stage','full','--out',str(admit)]
for owner in owners:args+=['--owner-uuid',owner]
p=run('runtime-full',args)
record('runtime-full-valid',p.returncode==0,{'exit':p.returncode},'accept')
source=list(yaml.safe_load_all((admit/'pilot-bundle.yaml').read_text()))
for name,mutation in [('runtime-bindings-cover-both-policies','binding'),('runtime-rules-still-cover-workspaces','rules')]:
    docs=copy.deepcopy(source)
    if mutation=='binding':
        for doc in docs:
            if doc['kind']=='ValidatingAdmissionPolicyBinding':doc['spec']['policyName']='lab-runtime-static-pod'
    else:
        for doc in docs:
            if doc['kind']=='ValidatingWebhookConfiguration':
                for hook in doc['webhooks']:hook['rules'][0]['resources']=['configmaps']
    file=OUT/(name+'.yaml');file.write_text(yaml.safe_dump_all(docs,sort_keys=False))
    args=['sh','deploy/lab-runtime/validate-pilot-bundle.sh','--bundle',str(file),'--stage','full']
    for owner in owners:args+=['--owner-uuid',owner]
    p=run(name,args);record(name,p.returncode!=0,{'exit':p.returncode},'reject altered effective admission coverage')

summary={'passed':sum(r['passed'] for r in ROWS),'failed':sum(not r['passed'] for r in ROWS),'real_cluster_write':False,'rows':ROWS}
(OUT/'review.json').write_text(json.dumps(summary,indent=2));print(json.dumps({'out':str(OUT),'passed':summary['passed'],'failed':summary['failed']}))
sys.exit(1 if summary['failed'] else 0)

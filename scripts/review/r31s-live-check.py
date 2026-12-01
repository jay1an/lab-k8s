#!/usr/bin/env python3
"""Verify the installed Policy patch using normal sessions; never start workspaces."""
import json
from pathlib import Path
import subprocess
import sys
import uuid

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'deploy/coder-candidate/home-pilot-r22/operator'))
from common import BASE,BUNDLE,Browser,browser_for,kubeops,old_admin,private_write
from policy_release_r30k import preserved,checked


def main():
    bundle=ROOT/'target/prepare-policy-r31s'; plan=json.loads((bundle/'PLAN.json').read_text())
    if not json.loads((bundle/'checks/published.json').read_text()).get('updated'):
        raise ValueError('install the prepared Policy patch first')
    preserved(plan); target=plan['targets'][0]; deployed=checked(target)
    actual=next(c['image'] for c in deployed['spec']['template']['spec']['containers'] if c['name']==target['container'])
    if actual!=target['image'] or deployed['status'].get('readyReplicas')!=1:
        raise ValueError('expected Policy image is not ready')
    protected=json.loads((bundle/'evidence/protected-services-before.json').read_text())
    for name,old in protected.items():
        obj=kubeops.get('deployment',name,old['namespace'])
        if obj['metadata']['uid']!=old['uid'] or obj['spec']['template']['spec']!=old['pod_spec']:
            raise ValueError('another control service changed')
    result={'policy_image':actual,'runtime_portal_preserved':True}
    unknown='/api/v2/lab/platform/workspaces/'+str(uuid.uuid4())+'/usage'
    anonymous=Browser(); status,_,_=anonymous.request('GET',BASE+unknown,expected=(401,))
    result['anonymous_usage_http']=status
    accounts=json.loads((BUNDLE/'private/accounts.json').read_text())
    if isinstance(accounts,dict):accounts=accounts.get('accounts',list(accounts.values()))
    own_workspace=None; normal=[]
    for account,admin in [(old_admin(),True)]+[(x,False) for x in accounts]:
        with browser_for(account,admin=admin) as browser:
            me=browser.api('GET','/api/v2/lab/platform/me')
            normal.append({'owner':me['subject']['coder_user_id'],'admin':me['subject']['is_admin'],
                           'home_status':me['home']['status'],'me_http':200})
            if account['coder_user_id']=='0a985f29-705f-46bb-bf6d-caf0e8915d62':
                status,_,_=browser.request('GET',BASE+unknown,expected=(404,))
                result['authenticated_unbound_usage_http']=status
                items=browser.api('GET','/api/v2/lab/platform/workspaces')['items']
                for workspace in items[:5]:
                    status,_,raw=browser.request('GET',BASE+'/api/v2/lab/platform/workspaces/'+workspace['id']+'/usage',expected=(200,404))
                    if status==200:
                        value=json.loads(raw); own_workspace=workspace['id']
                        if value['workspace_id']!=own_workspace:raise ValueError('workspace usage identity mismatch')
                        result['own_workspace_usage']={'http':status,'workspace_id':own_workspace,'status':value['status']};break
                if own_workspace is None:raise ValueError('no existing owned binding available for the positive control')
            elif account['coder_user_id']=='ad3c6499-6743-4726-b209-836922715c87':
                if own_workspace is None:raise ValueError('run the owned positive control before the cross-owner check')
                status,_,_=browser.request('GET',BASE+'/api/v2/lab/platform/workspaces/'+own_workspace+'/usage',expected=(404,))
                result['cross_owner_usage_http']=status
            template=browser.api('GET','/api/v2/templates/68050cc3-94a0-4f31-95ba-8cefacb957fd')
            if template['active_version_id']!='69d92772-2fa8-496f-a95a-18ea5884b67e':
                raise ValueError('the accepted template changed')
    result['normal_sessions']=normal
    quota_before=json.loads((ROOT/'target/prepare-control-r31q/evidence/quota-after.json').read_text())
    for before in quota_before:
        obj=kubeops.get('resourcequota','lab-runtime-budget','coder-u-'+before['owner'])
        if obj['spec']['hard']!=before['hard']:raise ValueError('managed quotas changed')
    result['public_quotas_preserved']=True
    claims=json.loads(kubeops.kube(['get','pvc','-A','-o','json']))['items']
    result['claims']=len(claims)
    public=[x for x in claims if x['metadata'].get('labels',{}).get('lab.example/public-volume') in ('models','datasets')]
    if len(public)!=4 or any(x['status']['phase']!='Bound' or x['spec']['accessModes']!=['ReadOnlyMany'] for x in public):
        raise ValueError('public NAS bindings changed')
    pods=json.loads(kubeops.kube(['get','pods','-A','-o','json']))['items']
    result['running_workspace_pods']=sum(1 for p in pods if p['metadata']['namespace'].startswith('coder-u-') and p['status'].get('phase')=='Running')
    units=subprocess.run(['systemctl','is-active','lab-storage-observer-nfs.service','lab-storage-observer-longhorn.service'],capture_output=True,text=True)
    result['observers']=units.stdout.splitlines()
    if units.returncode or result['observers']!=['active','active']:raise ValueError('existing observers are not active')
    result['passed']=True;private_write(bundle/'evidence/live-check.json',result);print(json.dumps(result))


if __name__=='__main__':main()

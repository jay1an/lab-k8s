"""Run a bounded real workspace lifecycle on the private R57 version and QA owner only."""
import json
from pathlib import Path
import re
import secrets
import sys
import time
import uuid

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import transfer
from transfer import tpl,r,p,require,k
from template import w

owner=tpl.owner
store=tpl.folder/'workspace.json'
params=dict(cpu='1',memory='2',gpu_count='0',host='auto',environment='cpu-dev-diagnostics-r26',personal_image_id=r.IMAGE)


def save(state,**values):
    state.update(values)
    tmp=store.with_suffix('.next')
    tmp.write_text(json.dumps(state))
    tmp.replace(store)


def get_pods(wid):
    return json.loads(k('-n',w.ns,'get','pods','-l','lab.example/workspace-id='+wid,'-o','json'))['items']


def clean(s):
    usage=w.api(s,p.platform+'/me')['usage']
    return all(usage[key][field]==0 for key in ('usage','reserved') for field in
               ('workspaces','cpu_millicores','memory_bytes','gpu_standard'))


def path(state):
    return '/api/v2/workspaces/'+str(uuid.UUID(state['wid']))


def check_item(item,state):
    require(item['owner_id']==owner and item['name']==state['name'] and item['id']!=w.wid
            and item['template_id']==tpl.template_id and item['latest_build']['template_version_id']==state['vid'],
            'wrong workspace, owner or template')
    if 'wid' in state:
        require(item['id']==state['wid'] and item['latest_build']['id']==state['build'],'build changed')
    return item['latest_build']


def describe(s,state):
    b=check_item(w.api(s,path(state)),state)
    print('Coder',b['transition'],b['status'],b['job']['status'],'pods',len(get_pods(state['wid'])))
    if b['job']['status']=='failed':
        for line in w.api(s,'/api/v2/workspacebuilds/'+b['id']+'/logs'):
            msg=re.sub(r'\x1b\[[0-9;]*[mK]','',line['output'])
            if re.search('error|failed|forbidden|denied|invalid|could not|not found|program output|exit status|unable to|conflict|unknown|permission',msg,re.I) and not re.search('password|secret|token|session|cookie|Bearer',msg,re.I):
                print(re.sub(r'[a-zA-Z0-9/+=_-]{55,}','[omitted]',msg)[:192])


def wait(s,state):
    start=time.monotonic()
    for _ in range(120):
        b=w.api(s,'/api/v2/workspacebuilds/'+state['build'])
        require(b['workspace_id']==state['wid'] and b['template_version_id']==state['vid'],'build drift')
        if b['job']['status'] in ('failed','canceled'):
            describe(s,state)
            raise RuntimeError('candidate build failed')
        if b['job']['status']=='succeeded':
            if b['transition']!='start' or any(a['status']=='connected' and a.get('lifecycle_state')=='ready'
                   for res in b['resources'] for a in res.get('agents') or []):
                print('PASS',b['transition'],'waited',round(time.monotonic()-start,1),'s')
                return b
        time.sleep(2)
    describe(s,state)
    raise RuntimeError('agent or transition timeout')


def transition(s,state,action):
    current=check_item(w.api(s,path(state)),state)
    require(current['status'] in {'start':('stopped',),'stop':('running','failed'),'delete':('stopped',)}[action],
            'unexpected transition')
    b=w.api(s,path(state)+'/builds',dict(transition=action))
    require(b['workspace_id']==state['wid'] and b['template_version_id']==state['vid'],'wrong version')
    save(state,build=b['id'])
    return wait(s,state)


def released(s,state):
    for _ in range(50):
        if not get_pods(state['wid']) and clean(s):
            print('PASS CPU, memory, workspace reservation and pods released')
            return
        time.sleep(2)
    raise RuntimeError('reservation release pending')


def verify(s,state,b,op):
    current=check_item(w.api(s,path(state)),state)
    require(current['status']=='running' and current['id']==b['id'],'workspace state')
    actual={q['name']:q['value'] for q in w.api(s,'/api/v2/workspacebuilds/'+b['id']+'/parameters')}
    require(actual==params,'wrong personal image parameters')
    pod,=get_pods(state['wid'])
    spec=pod['spec']
    dev,=[c for c in spec['containers'] if c['name']=='dev']
    require(dev['image']==tpl.pinned.REF and dev['imagePullPolicy']=='Never' and
            'nvidia.com/gpu' not in dev['resources']['limits'] and spec['nodeName'] in tpl.pinned.TARGETS,
            'unexpected selected image or GPU')
    env={e['name']:e.get('value') for e in dev['env']}
    require(env['LAB_ENV_PERSONAL_IMAGE_ID']==r.IMAGE and env['LAB_ENV_IMAGE_JUPYTER']=='true','env mismatch')
    mounts={v['mountPath']:v for v in dev['volumeMounts']}
    require('/exchange' in mounts and spec['securityContext']['runAsUser']==w.b['posix_uid'],'storage identity mismatch')
    require({v['name']:v for v in spec['volumes']}[mounts['/exchange']['name']]['persistentVolumeClaim']['claimName']==w.claim,
            'exchange claim mismatch')
    # Public claims are granted per account. R44 currently has no public PVC.
    envs=json.loads(k('-n','lab-policy','get','deploy','lab-policy','-o','json'))['spec']['template']['spec']['containers'][0]['env']
    value,=[e['value'] for e in envs if e['name']=='LAB_PUBLIC_VOLUME_CLAIMS']
    allowed=set(json.loads(value).get(owner,[]))
    require(allowed<={'datasets','models'},'unrecognized public claims')
    actual={folder for folder in ('datasets','models') if '/'+folder in mounts}
    require(allowed==actual and all(mounts['/'+folder].get('readOnly') is True for folder in actual),
            'public data permissions changed')
    home=mounts['/home/'+p.student]
    claims={v['name']:v['persistentVolumeClaim']['claimName'] for v in spec['volumes'] if 'persistentVolumeClaim' in v}
    require(claims[home['name']]=='home-'+owner.replace('-','') and
            set(claims.values())=={claims[home['name']],w.claim}|allowed,'unexpected claims')
    print('PASS CPU workspace, exact private digest, UID, home, exchange and',len(allowed),'authorized public claims on',spec['nodeName'])
    # Only the R57 private image check needs the R54 terminal probe.
    # Loading it also selects the R54 trial record in the old QA client.
    from r54.check import terminal
    terminal(s,b,op,False)
    save(state,**{op:True,op+'_build':b['id']})
    print('PASS browser terminal pip and Jupyter',op)


def run(s,vid,mode):
    state=json.loads(store.read_text()) if store.exists() else {}
    if state.get('deleted'):
        if state['vid']==vid and state.get('verify'):
            print('Already verified and closed')
            return
        store.rename(store.with_name(state['name']+'-closed.json'))
        state={}
    if not state:
        require(mode=='--run' and clean(s),'trial not in a clean state')
        save(state,name='r57-'+secrets.token_hex(5),vid=vid)
    require(re.fullmatch('r57-[0-9a-f]{10}',state['name']) and (mode in ('--status','--retire') or state['vid']==vid),'trial changed')
    if 'wid' not in state:
        existing=[x for x in w.api(s,'/api/v2/workspaces?q=owner:me')['workspaces'] if x['name']==state['name']]
        require(not existing and mode=='--run' and clean(s),'check incomplete workspace registration')
        item=w.api(s,'/api/v2/users/'+owner+'/workspaces',dict(template_version_id=vid,name=state['name'],
            rich_parameter_values=[dict(name=a,value=b) for a,b in params.items()]))
        b=check_item(item,state)
        save(state,wid=item['id'],build=b['id'])
        print('Created',state['name'],'on inactive CPU template')
    if mode=='--status':
        return describe(s,state)
    if mode=='--run':
        b=wait(s,state)
        if not state.get('install'):
            verify(s,state,b,'install')
        if not state.get('verify'):
            if b['transition']=='start' and state.get('install_build')==b['id']:
                b=transition(s,state,'stop')
            if b['transition']=='stop':
                released(s,state)
                b=transition(s,state,'start')
            require(b['id']!=state.get('install_build'),'restart evidence missing')
            verify(s,state,b,'verify')
    b=check_item(w.api(s,path(state)),state)
    if b['status'] in ('running','failed'):
        require(b['transition']=='start','unexpected failed transition')
        transition(s,state,'stop')
    released(s,state)
    transition(s,state,'delete')
    released(s,state)
    require(not any(x['id']==state['wid'] for x in w.api(s,'/api/v2/workspaces?q=owner:me')['workspaces']),
            'trial remains visible')
    save(state,deleted=True)
    print('PASS retired only the R57 test workspace')


def main():
    require(sys.argv[1:] in (['--run'],['--status'],['--retire']),'use --run, --status or --retire')
    with p.single_runner(p.state,'verify'):
        vid=tpl.checked_version(tpl.build())
        if sys.argv[1]=='--run':
            transfer.nodes()
            transfer.confirm()
        with w.login(w.a) as s:
            require(w.read(s)['status']=='stopped','existing QA workspace not stopped')
            s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
            run(s,vid,sys.argv[1])


if __name__=='__main__':
    main()

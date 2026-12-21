"""R55. Stage the reviewed OCI on 02 before using --policy. No database or host credentials persisted."""
import sys,json,copy,hashlib,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from catalog import root,k,require,old,new,refs,catalog,register,verify
sys.path.insert(0,str(root/'scripts/operations/control02'))
import paper_r47 as prior
folder=root/'target/r55-merged/web/lab-portal/dist'
js='assets/index-BJrvHS96.js'
hashes={'index.html':'af5c1e047bacfa7aebe0f425ed78c9854081c574471dde5447145d250b51db3b',
        js:'378054f3f2983f59825f256ea78446971db42f218a325c71b9b3f7e3ae1cbdf9',
        'assets/index-CbXY928s.css':prior.hashes['assets/index-CbXY928s.css']}
def assets():
    meta=json.loads((folder/'build-metadata.json').read_text())
    require(meta['source_ref']=='6de085d9a8dc1201a19cfe91d4c5b667a7c8e8f0' and meta['source_verified'] and not meta['dirty'] and meta['environment']=='production' and not meta['fixture_allowed'],'portal provenance')
    meta['files']=[f for f in meta['files'] if f['path'] in hashes]
    data={'build-metadata.json':json.dumps(meta,indent=2)+'\n'}
    for p,h in hashes.items():
        b=(folder/p).read_bytes()
        require(hashlib.sha256(b).hexdigest()==h,'portal asset')
        data[Path(p).name]=b.decode()
    return data
def config(ns,label,data,dry):
    o=dict(apiVersion='v1',kind='ConfigMap',metadata=dict(name=label,namespace=ns),immutable=True,data=data)
    if not k('-n',ns,'get','cm',label,'--ignore-not-found','-o','name'):
        print(k('create','--dry-run='+('server' if dry else 'none'),'-f','-',data=json.dumps(o)))
        if dry:return
    got=json.loads(k('-n',ns,'get','cm',label,'-o','json'))
    require(got.get('immutable') and got['data']==data,'config changed')
def deploy(ns,name,before,after,dry,check):
    def patch(a,b):
        ops=[dict(op='test',path='/spec/template',value=a),dict(op='replace',path='/spec/template',value=b)]
        return json.loads(k('-n',ns,'patch','deployment/'+name,'--type=json','--patch-file=/dev/stdin','--dry-run='+('server' if dry else 'none'),'-o','json',data=json.dumps(ops)))['spec']['template']
    def wait():
        print(k('-n',ns,'rollout','status','deployment/'+name,'--timeout=140s'))
    applied=patch(before,after)
    if dry:
        print('PASS server validation',name)
        return
    try:
        wait()
        time.sleep(4)
        check()
    except BaseException:
        patch(applied,before)
        wait()
        raise
def policy(cat,dry):
    ns='lab-policy'
    if not dry:
        node=json.loads(k('get','node','lab-control-02','-o','json'))
        require(any(new in item['names'] for item in node['status']['images']),'02 cache not yet confirmed')
    before=json.loads(k('-n',ns,'get','deploy',ns,'-o','json'))['spec']['template']
    after=copy.deepcopy(before)
    spec=after['spec']
    c,=spec['containers']
    label='workspace-images-'+hashlib.sha256(json.dumps(cat,sort_keys=True).encode()).hexdigest()[:12]
    cfg={'images.json':json.dumps(cat,sort_keys=True)}
    if c['image']==new:
        require(spec['volumes'][0]['name']==label,'live catalog mismatch')
        config(ns,label,cfg,dry)
        if not dry:register(cat);verify(cat)
        return
    require(c['image']==old and c['imagePullPolicy']=='Never' and not spec.get('volumes') and not c.get('volumeMounts') and spec['nodeSelector']['kubernetes.io/hostname']=='lab-control-02','policy baseline')
    allow,=[e for e in c['env'] if e['name']=='LAB_POLICY_APPROVED_OFFLINE_IMAGES']
    require(allow['value']==refs['gpu-t4-pytorch-r33'],'approval list drift')
    allow['value']=','.join(refs.values())
    c['image']=new
    c['env'].append(dict(name='LAB_POLICY_WORKSPACE_IMAGES_CATALOG',value='/etc/lab-images/images.json'))
    spec['volumes']=[dict(name=label,configMap=dict(name=label))]
    c['volumeMounts']=[dict(name=label,mountPath='/etc/lab-images',readOnly=True)]
    config(ns,label,cfg,dry)
    def validate():
        register(cat)
        verify(cat)
    deploy(ns,ns,before,after,dry,validate)
def portal(cat,dry):
    if not dry:verify(cat)
    prior.verify_portal()
    ns='lab-portal-candidate'
    label='portal-r55-378054f3f298'
    data=assets()
    before=json.loads(k('-n',ns,'get','deploy',ns,'-o','json'))['spec']['template']
    after=copy.deepcopy(before)
    spec=after['spec']
    c,=spec['containers']
    require(c['image']==prior.portal['image'],'portal drift')
    spec['volumes'].append(dict(name=label,configMap=dict(name=label)))
    changed=[m for m in c['volumeMounts'] if m['name']==prior.release and m['subPath'] in data]
    require(len(changed)==3,'mount drift')
    for m in changed:m['name']=label
    c['volumeMounts'].append(dict(name=label,readOnly=True,subPath=Path(js).name,mountPath='/usr/share/nginx/html/'+js))
    config(ns,label,data,dry)
    def validate():
        for p,h in hashes.items():
            require(hashlib.sha256(prior.fetch('' if p=='index.html' else p)).hexdigest()==h,'live asset '+p)
        verify(cat)
    deploy(ns,ns,before,after,dry,validate)
if __name__=='__main__':
    mode=sys.argv[1:]
    require(mode in (['--check'],['--policy'],['--portal'],['--verify']),'mode')
    cat=catalog()
    if mode in (['--check'],['--policy']):policy(cat,mode==['--check'])
    if mode in (['--check'],['--portal']):portal(cat,mode==['--check'])
    if mode==['--verify']:verify(cat)

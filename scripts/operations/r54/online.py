"""R54 staged templates, scoped egress and guarded promotion."""
import sys,json,tarfile,io,hashlib,uuid,base64
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from index import root,state,ns,host,src,k,apply
sys.path[:0]=[str(root/'scripts/review/r53'),str(src)]
import stage as pilot
from stage import r,t,w,require
from render_workspace_policy import workspace_policy
owners=[str(uuid.UUID(json.loads((root/'target'/d/'binding.json').read_text())['coder_uuid'])) for d in ['r50-acceptance','r50-r22a','r50-r22b']]
require(owners[0]==w.b['coder_uuid'] and len(set(owners))==3,'owners')
def access(owner):
    o=workspace_policy(owner,w.wid)
    m=o['metadata']
    m['name']='r54-managed-python-index'
    m['annotations'].pop('lab.example/workspace-id')
    m['labels'].pop('lab.example/managed-by')
    labels=json.loads(k('get','ns',m['namespace'],'-o','json'))['metadata']['labels']
    require(labels.get('lab.example/owner-id')==owner and labels.get('lab.example/managed-by')=='lab-runtime' and 'lab.example/suspended' not in labels,'owner drift')
    sel=o['spec']['podSelector']
    sel['matchLabels'].pop('lab.example/workspace-id')
    sel['matchExpressions']=[dict(key='lab.example/workspace-id',operator='Exists')]
    apply(o)
def build(name):
    old,body=pilot.candidate(name)
    cert=base64.b64encode((state/'index.crt').read_bytes()).decode()
    out=io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(body)) as f,tarfile.open(fileobj=out,mode='w') as dest:
        for item in f:
            if item.name!='main.tf':
                dest.addfile(item,f.extractfile(item) if item.isfile() else None)
                continue
            tf=f.extractfile(item).read().decode()
            gate='if [ "$CODER_OWNER_ID" = "'+owners[0]+'" ]; then'
            require(tf.count(gate)==1,'pilot gate')
            tf=tf.replace(gate,'if [ "${contains('+json.dumps(owners)+', data.coder_workspace_owner.current.id)}" = "true" ]; then')
            anchor='              python3 -IB /tmp/lab-student-env/student_env.py ensure'
            require(tf.count(anchor)==1,'ensure')
            tf=tf.replace(anchor,f"""              printf '%s' '{cert}' | base64 -d > /tmp/lab-student-env/index.crt
              export LAB_PYPI_URL=https://{host}:8443/simple/
              cat /tmp/coder-ca-bundle.pem /tmp/lab-student-env/index.crt > /tmp/lab-student-env/ca-bundle.pem
              export SSL_CERT_FILE=/tmp/lab-student-env/ca-bundle.pem PIP_CERT=/tmp/lab-student-env/ca-bundle.pem
              export PIP_DISABLE_PIP_VERSION_CHECK=1
              unset PIP_EXTRA_INDEX_URL PIP_TRUSTED_HOST
"""+anchor)
            data=tf.encode()
            item.size=len(data)
            dest.addfile(item,io.BytesIO(data))
    return out.getvalue()
def marker(name):
    return state/(name+'-'+hashlib.sha256(build(name)).hexdigest()[:10]+'.json')
def version(name):
    d=json.loads(marker(name).read_text())
    require(d['sha']==hashlib.sha256(build(name)).hexdigest(),'version drift')
    return d['id']
if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='stage':
        access(owners[0])
        with t.trial_support.maintenance(r.d) as token:
            for name in r.pins:
                original=json.loads(r.marker(name).read_text())['id']
                t.stage(token,build(name),dict(r.old[name],new_version=original),marker(name),name,'r54-online-',existing_exchange=True)
    elif mode in ('activate','rollback'):
        if mode=='activate':
            for name in r.pins: require((state/(name+'.pass')).read_text()==version(name),'check trial')
            for owner in owners:access(owner)
        ctx=dict(body=build,marker=marker,old={n:dict(r.old[n],new_version=json.loads(r.marker(n).read_text())['id']) for n in r.pins})
        with t.trial_support.maintenance(r.d) as token:
            r.promote(token,mode=='rollback',**ctx)
    else:raise SystemExit('stage, activate or rollback')

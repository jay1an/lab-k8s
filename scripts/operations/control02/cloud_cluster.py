"""Prebind narrow NAS paths on 02. Exercise only read-only mounts and private paths."""
import json
from pathlib import Path
import runpy
import secrets
import subprocess
import time
import urllib.request

here = Path(__file__).resolve().parent
rt = runpy.run_path(str(here/'cloud_runtime_target.py'))
m = runpy.run_path(str(here/'move.py'))
check = rt['check']
ns = 'lab-cloud'
node = 'lab-control-02'
images = {role:rt['alias'](role,digest) for _,digest,role in rt['images'].values()}
paths = {'datasets':('datasets','/datasets'), 'models':('models','/models'),
         'data':('research-archive/nextcloud-data','/archive-store/nextcloud-data'),
         'archive':('research-archive/archive','/archive-ro')}
owner = {'lab.example/managed':'cloud-02'}
selector = {'app':'cloud-path-probe'}
security = {'allowPrivilegeEscalation':False,'readOnlyRootFilesystem':True,
            'capabilities':{'drop':['ALL']}}


def k(*args, stdin=None):
    return m['k'](ns,*args,stdin=stdin)


def ensure(kind,name,spec,api='v1'):
    obj = {'apiVersion':api,'kind':kind,'metadata':{'name':name,'labels':owner},'spec':spec}
    raw = k('get',kind,name,'--ignore-not-found','-o','json')
    if not raw:
        raw = k('create','-f','-','-o','json',stdin=json.dumps(obj))
    state = json.loads(raw)
    check(state['metadata'].get('labels',{}).get('lab.example/managed')=='cloud-02',
          'unmanaged '+name)
    for field,value in spec.items():
        got = state['spec'].get(field,'' if field=='storageClassName' else None)
        if field=='claimRef':
            check(all(got.get(f)==v for f,v in value.items()), 'claim mismatch')
        else:
            check(got==value,'unexpected '+name+' '+field)


def volume(name):
    relative,_ = paths[name]
    claim = 'lab-cloud-'+name+'-02'
    common = {'storageClassName':'','volumeMode':'Filesystem','accessModes':['ReadOnlyMany']}
    # Static local attachment, not a quota or a dynamically allocated NAS directory.
    size = {'storage':'1Gi'}
    pv = dict(common,capacity=size,persistentVolumeReclaimPolicy='Retain',
              local={'path':str(rt['base']/relative)},claimRef={'namespace':ns,'name':claim},
              nodeAffinity={'required':{'nodeSelectorTerms':[{'matchExpressions':[
                  {'key':'kubernetes.io/hostname','operator':'In','values':[node]}]}]}})
    pvc = dict(common,volumeName=claim,resources={'requests':size})
    return claim,pv,pvc


def setup():
    labels = dict(owner, **{'pod-security.kubernetes.io/enforce':'restricted'})
    raw = k('get','namespace',ns,'--ignore-not-found','-o','json')
    if not raw:
        obj = {'apiVersion':'v1','kind':'Namespace','metadata':{'name':ns,'labels':labels}}
        raw = k('create','-f','-','-o','json',stdin=json.dumps(obj))
    actual = json.loads(raw)['metadata']['labels']
    check(labels.items()<=actual.items(), 'unexpected cloud namespace')
    ensure('NetworkPolicy','deny-default',{'podSelector':{},'policyTypes':['Ingress','Egress']},
           'networking.k8s.io/v1')
    addr=m['get'](ns,'node',m['old'])['metadata']['annotations']['projectcalico.org/IPv4VXLANTunnelAddr']
    check(addr=='172.20.242.0','unexpected control tunnel')
    ensure('NetworkPolicy','cloud-paths',{
        'podSelector':{'matchLabels':selector},'policyTypes':['Ingress','Egress'],
        'ingress':[{'from':[{'ipBlock':{'cidr':ip+'/32'}} for ip in [addr,'192.168.1.205']],
                    'ports':[{'port':8080,'protocol':'TCP'}]}],
        'egress':[{'to':[{'ipBlock':{'cidr':'192.168.1.205/32'}}],
                   'ports':[{'port':443,'protocol':'TCP'}]}]},'networking.k8s.io/v1')
    for name in paths:
        claim,pv,pvc = volume(name)
        ensure('PersistentVolume',claim,pv)
        ensure('PersistentVolumeClaim',claim,pvc)
        k('wait','--for=jsonpath={.status.phase}=Bound','pvc/'+claim,'--timeout=40s')
        print('Bound',claim,flush=True)


def probe(name):
    volumes = []
    mounts = []
    for key,(_,dest) in paths.items():
        volumes.append({'name':key,'persistentVolumeClaim':{'claimName':volume(key)[0],'readOnly':True}})
        mounts.append({'name':key,'mountPath':dest,'readOnly':True})
    nginx = """pid /tmp/probe.pid; daemon off; error_log stderr warn;
events { worker_connections 64; }
http { access_log off; client_body_temp_path /tmp/b; proxy_temp_path /tmp/p;
fastcgi_temp_path /tmp/f; scgi_temp_path /tmp/s; uwsgi_temp_path /tmp/u;
server { listen 8080; location = /healthz { return 200 'PROBE_NAME'; } location / { return 404; } } }
""".replace('PROBE_NAME',name)
    spec = dict(m['placement'](node),restartPolicy='Never',activeDeadlineSeconds=140,
                terminationGracePeriodSeconds=2,automountServiceAccountToken=False,enableServiceLinks=False,
                securityContext={'runAsUser':99,'runAsGroup':99,'runAsNonRoot':True,
                                 'seccompProfile':{'type':'RuntimeDefault'}},
                hostAliases=[{'ip':'192.168.1.205','hostnames':['idp.lab.apple1ab.site']}],
                volumes=volumes+[{'name':'scratch','emptyDir':{'medium':'Memory','sizeLimit':'8Mi'}}],
                containers=[
                    {'name':'check','image':images['app'],'imagePullPolicy':'Never',
                     'securityContext':security,'volumeMounts':mounts,'command':['sleep','135']},
                    {'name':'web','image':images['web'],'imagePullPolicy':'Never','securityContext':security,
                     'volumeMounts':[{'name':'scratch','mountPath':'/tmp'}],
                     'command':['sh','-ec','printf "%s" "$1" >/tmp/check.conf; exec nginx -c /tmp/check.conf',
                                'probe',nginx]}])
    return {'apiVersion':'v1','kind':'Pod','metadata':{'name':name,'labels':dict(selector,trial=name)},
            'spec':spec}


def verify(name):
    def execute(*args):
        return k('exec',name,'-c','check','--',*args)
    records = [line.split() for line in execute('cat','/proc/self/mountinfo').splitlines()]
    for key,(source,dest) in paths.items():
        matches = [r for r in records if r[4]==dest]
        check(len(matches)==1, 'missing mount '+key)
        row = matches[0]
        idx = row.index('-')
        server = row[idx+2]
        print(key,row[idx+1],server,row[3],row[5],flush=True)
        check(row[idx+1]=='nfs4' and 'ro' in row[5].split(',') and
              server.startswith('192.168.1.201:/nas/'), 'not a read-only NAS mount')
        check((server.rstrip('/')+'/'+row[3].lstrip('/')).rstrip('/')=='192.168.1.201:/nas/'+source,
              'wrong NAS subtree '+key)
        execute('sh','-ec','test -r "$1" && test -x "$1" && ! test -w "$1"','probe',dest)
    execute('sh','-ec','cd /archive-store/nextcloud-data; test -f .ncdata || test -f .ocdata')
    print('PASS UID 99 and all four read-only NFS paths',flush=True)
    response = execute('php','-r',"""
    $issuer='https://idp.lab.apple1ab.site/realms/lab-candidate';
    $c=curl_init($issuer.'/.well-known/openid-configuration');
    curl_setopt_array($c,[CURLOPT_RETURNTRANSFER=>true,CURLOPT_TIMEOUT=>8,CURLOPT_PROXY=>'']);
    $body=curl_exec($c);
    echo json_encode([curl_errno($c),curl_getinfo($c,CURLINFO_HTTP_CODE),
        (json_decode($body?:'{}',true)['issuer']??'')===$issuer]);
    """)
    print('IdP curl, HTTP, issuer',response,flush=True)
    check(json.loads(response)==[0,200,True],'IdP discovery failed')


def test_paths():
    name = 'cloud-probe-'+secrets.token_hex(5)
    pod = probe(name)
    svc = {'apiVersion':'v1','kind':'Service','metadata':{'name':name},
           'spec':{'type':'ClusterIP','selector':{'trial':name},'ports':[{'port':8080,'targetPort':8080}]}}
    created = []
    try:
        for obj in [pod,svc]:
            state=json.loads(k('create','-f','-','-o','json',stdin=json.dumps(obj)))
            created.append(obj['kind'])
        k('wait','--for=condition=Ready','pod/'+name,'--timeout=70s')
        verify(name)
        ip=state['spec']['clusterIP']
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for attempt in range(5):
            try:
                with opener.open('http://'+ip+':8080/healthz',timeout=3) as r:
                    check(r.status==200 and r.read().decode()==name,'wrong upstream')
                break
            except OSError:
                if attempt==4:
                    raise
                time.sleep(1)
        print('PASS 01 to 02 private service',flush=True)
    finally:
        for kind in reversed(created):
            subprocess.run(['kubectl','-n',ns,'delete',kind,name,'--timeout=30s'],check=False)


if __name__=='__main__':
    m['stage']['preflight']()
    setup()
    test_paths()

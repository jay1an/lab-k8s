"""Isolated Coder + disposable Postgres and Terraform-created test workspace only."""
import io
import json
import secrets
import subprocess as sp
import sys
import tarfile
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import requests

sys.path.insert(0,str(Path(__file__).resolve().parent))
import exchange_pair as pair
import exchange_lifecycle as life
import exchange_nc_trial as nc
from exchange_lifecycle import NS, cmd, create, get, remove, check
from exchange_trial_web import support, stop

PACK=life.ROOT/'target/review-round9f/execution-2b62fc5b/rebuilt/runtime-pack'
CODER='ghcr.io/coder/coder@sha256:16d20b8bdda73cda5eb5f00d3992dc1a18f797f41422099761a798756dfdcc74'
PG='public.ecr.aws/docker/library/postgres@sha256:e3d24f6906d0760bf4da0dae872415391ededefad23fd471c47dc53b0ddf3c42'


def obj(kind,name,api='v1',**kw):
    return create(dict(kind=kind,apiVersion=api,metadata=dict(name=name,namespace=NS),**kw))


def forward(stack,name,port):
    local=support.free_port()
    p=sp.Popen(['kubectl','-n',NS,'port-forward','--address=127.0.0.1','pod/'+name,str(local)+':'+str(port)],
               stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    stack.callback(stop,p)
    return '127.0.0.1:'+str(local)


def server(stack):
    rbac='rbac.authorization.k8s.io/v1'
    obj('ServiceAccount','builder')
    obj('Role','builder',rbac,rules=[
        dict(apiGroups=[''],resources=['pods'],verbs=['create']),
        dict(apiGroups=[''],resources=['pods'],verbs=['get','delete'],resourceNames=['work'])])
    obj('RoleBinding','builder',rbac,subjects=[dict(kind='ServiceAccount',name='builder',namespace=NS)],
        roleRef=dict(kind='Role',name='builder',apiGroup=rbac.split('/')[0]))
    svc=obj('Service','trial',spec=dict(selector={'app':'trial'},ports=[dict(port=3000)]))
    access='http://'+svc['spec']['clusterIP']+':3000'
    def rule(app):
        return dict(podSelector=dict(matchLabels={'app':app}))
    port=[dict(protocol='TCP',port=3000)]
    obj('NetworkPolicy','server','networking.k8s.io/v1',
        spec=dict(**rule('trial'),policyTypes=['Ingress','Egress'],
                  ingress=[{'from':[rule('work')],'ports':port}],
                  egress=[{'to':[{'ipBlock':{'cidr':ip+'/32'}}],'ports':[dict(protocol='TCP',port=p)]}
                          for ip,p in [('192.168.1.205',6443),('172.21.0.1',443)]]))
    obj('NetworkPolicy','agent','networking.k8s.io/v1',
        spec=dict(**rule('work'),policyTypes=['Egress'],egress=[{'to':[rule('trial')],'ports':port}]))
    def container(name,image,uid,mounts,**fields):
        return dict(name=name,image=image,imagePullPolicy='Never',
            securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,
                                 runAsUser=uid,runAsGroup=uid,capabilities=dict(drop=['ALL'])),
            volumeMounts=[dict(name=n,mountPath=m) for n,m in mounts.items()],**fields)
    password=secrets.token_hex(24)
    def env(**fields):
        return [dict(name=k,value=v) for k,v in fields.items()]
    pg=container('pg',PG,999,{'db':'/db','sock':'/var/run/postgresql','pgtmp':'/tmp'},
        env=env(POSTGRES_PASSWORD=password,PGDATA='/db/data'))
    coder=container('coder',CODER,1000,{'runtime':'/opt/lab/runtime','home':'/home/coder','tmp':'/tmp'},
        command=['/bin/sh','-ec','while [ ! -f /opt/lab/runtime/ready ]; do sleep 1; done; exec /opt/coder server --external-auth-github-default-provider-enable=false --oauth2-github-default-provider-enable=false'],
        env=env(CODER_PG_CONNECTION_URL='postgres://postgres:'+password+'@127.0.0.1:5432/postgres?sslmode=disable',
          CODER_TELEMETRY_ENABLE='false',CODER_UPDATE_CHECK='false',CODER_ACCESS_URL=access,
          CODER_PROVISIONER_DAEMONS='1',CODER_HTTP_ADDRESS='0.0.0.0:3000',
          TF_CLI_CONFIG_FILE='/opt/lab/runtime/terraformrc',HOME='/home/coder',
          PATH='/opt/lab/runtime/bin:/usr/local/bin:/usr/bin:/bin'))
    spec=pair.net.client_spec()
    spec.update(serviceAccountName='builder',automountServiceAccountToken=True,activeDeadlineSeconds=1600,
                securityContext=dict(runAsNonRoot=True,fsGroup=1000,seccompProfile=dict(type='RuntimeDefault')),
                containers=[pg,coder],volumes=[dict(name=n,emptyDir=dict(sizeLimit='2Gi'))
                                             for n in ('runtime','home','tmp','db','sock','pgtmp')])
    create(dict(apiVersion='v1',kind='Pod',metadata=dict(name='trial',labels=dict(app='trial')),spec=spec))
    cmd('wait','pod/trial','--for=condition=Ready','--timeout=45s')
    print('PASS dedicated server pod')
    archive=io.BytesIO()
    with tarfile.open(fileobj=archive,mode='w') as tar:
        for name in ['bin/terraform','terraformrc','providers']:
            tar.add(PACK/name,arcname=name)
    cmd('exec','-i','trial','-c','coder','--','sh','-ec',
        'cd /opt/lab/runtime; tar xf -; touch ready',data=archive.getvalue())
    time.sleep(6)
    url='http://'+forward(stack,'trial',3000)
    s=stack.enter_context(requests.Session())
    s.trust_env=False
    for _ in range(28):
        try:
            if s.get(url+'/api/v2/buildinfo',timeout=2).status_code==200:
                break
        except requests.RequestException:
            pass
        time.sleep(1)
    else:
        raise RuntimeError('Coder startup timeout')
    user=dict(email='trial@example.invalid',username='trial',password=secrets.token_urlsafe(24)+'aA1!',trial=False)
    result=s.post(url+'/api/v2/users/first',json=user,timeout=15)
    check(result.status_code==201,'first user '+str(result.status_code))
    result=s.post(url+'/api/v2/users/login',json={k:user[k] for k in ('email','password')},timeout=15)
    check(result.status_code==201,'login '+str(result.status_code))
    token=result.json()['session_token']
    s.headers['Coder-Session-Token']=token
    home=stack.enter_context(tempfile.TemporaryDirectory(dir='/dev/shm'))
    def cli(*args,session=token):
        run=sp.run([PACK/'bin/coder',*args],env=dict(HOME=home,PATH='/usr/bin:/bin',CODER_URL=url,
                   CODER_SESSION_TOKEN=session,NO_PROXY='*'),capture_output=True,text=True,timeout=155)
        if run.returncode:
            raise RuntimeError('trial Coder CLI '+args[0])
    cli('list')
    print('PASS Coder isolated first login')
    return cli,s,url,Path(home)


def diagnose():
    if cmd("get","pod","work","--ignore-not-found","-o","name"):
        print("work",get("pod","work")["status"]["phase"])
    pod=get('pod','trial')
    for c in pod['status'].get('containerStatuses',[]):
        print(c['name'],list(c['state']),c['state'].get('waiting',{}).get('reason'))


def template(cli,home):
    folder=home/'template'
    folder.mkdir()
    src=Path(__file__).with_suffix('.tf.in').read_text()
    src=src.replace('TRIAL_NS',NS).replace('TRIAL_IMAGE',life.IMAGE).replace('TRIAL_CLAIM','exchange-'+life.BINDING['storage_id'])
    (folder/'main.tf').write_text(src)
    cli('templates','push','trial','-d',str(folder),'-y')
    print('PASS Coder template provisioner')


def workspace(cli,s,url,action):
    args=['create','-t','trial'] if action=='create' else [action]
    cli(*args,'exchange','-y')
    for _ in range(55):
        response=s.get(url+'/api/v2/users/me/workspace/exchange',timeout=10)
        check(response.status_code==200,'workspace API '+str(response.status_code))
        build=response.json()['latest_build']
        if action=='stop' and build['status']=='stopped':
            check(not cmd('get','pod','work','--ignore-not-found','-o','name'),'work still running')
            print('PASS Coder stopped, pod gone')
            return
        if build['status']=='running':
            agents=[a for r in build['resources'] for a in r.get('agents') or []]
            if len(agents)==1 and agents[0]['status']=='connected':
                pod=get('pod','work')
                check(pod['spec']['automountServiceAccountToken'] is False,'unexpected token')
                print('PASS Coder',action,'agent connected',pod['spec']['nodeName'])
                return pod['metadata']['uid']
        time.sleep(2)
    raise RuntimeError('agent or workspace timeout')


def exercise(pod,service,claim):
    with ExitStack() as stack:
        try:
            cli,s,url,home=server(stack)
            template(cli,home)
            first=workspace(cli,s,url,'create')
            data=secrets.token_bytes(1048591)
            def remote(code,payload=b''):
                return cmd('exec','-i','work','--','python3','-IB','-c',code,data=payload)
            remote("import sys,os;assert os.getuid()==31011;open('/exchange/first.bin','xb').write(sys.stdin.buffer.read())",data)
            workspace(cli,s,url,'stop')
            print('Starting isolated Nextcloud')
            addr='https://'+forward(stack,pod['metadata']['name'],8443)
            work=service.workdir/'nc'
            work.mkdir()
            row={}
            case,occ=nc.setup(stack,work,[row],service.ca)
            state=service.state
            plan=json.loads((state/'plan.json').read_text())
            plan['nextcloud']['host']=plan['nextcloud']['host'].replace('127.0.0.1:8443',addr[8:])
            (state/'plan.json').write_text(json.dumps(plan))
            support.nc.apply_mount(occ,state)
            nc.visible(row,True)
            download=nc.request(row,'GET',row['path']+'first.bin')
            check(download.status_code==200 and download.content==data,'workspace download')
            check(nc.request(row,'PUT',row['path']+'return.bin',data=data[::-1]).status_code==201,'Cloud write')
            print('PASS Cloud read/write while stopped')
            second=workspace(cli,s,url,'start')
            check(second!=first,'pod not recreated')
            for path,expected in [('first.bin',data),('return.bin',data[::-1])]:
                check(remote("import sys;sys.stdout.buffer.write(open('/exchange/"+path+"','rb').read())")==expected,'restarted files')
            print('PASS both files after restart')
            workspace(cli,s,url,'stop')
            cli('delete','exchange','-y')
            check(get('pvc',claim['name'])['metadata']['uid']==claim['uid'],'claim replaced')
            check(nc.request(row,'GET',row['path']+'first.bin').content==data,'post-delete data')
            print('PASS Coder delete retained claim and Cloud file')
        except Exception:
            diagnose()
            raise


if __name__=='__main__':
    pair.main(exercise)

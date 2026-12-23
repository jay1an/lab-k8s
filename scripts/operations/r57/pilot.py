"""One real student and one pinned CPU archive. Private PG and loopback listeners only."""
import contextlib, hashlib, http.server, json, os, secrets, shutil, socket
import subprocess as sp, sys, tempfile, threading, time, uuid, shlex
from pathlib import Path
import requests

os.umask(0o077)
root=Path(__file__).resolve().parents[3]
base=root/'target/r57-live'
state=base/'cpu01'
state.mkdir(mode=0o700,exist_ok=True)
if state.is_symlink() or state.stat().st_uid!=os.getuid() or state.stat().st_mode & 0o077:
    sys.exit('private state required')
pg=root.parent/'tmp-pg/pg16/usr/lib'
images=root/'deploy/workspace-images'
sys.path[:0]=[str(root/'scripts/operations/r54'),str(images/'personal-ingest')]
import service
assert Path(service.__file__).resolve()==images/"personal-ingest/service.py"
sys.path.insert(0,str(Path(__file__).resolve().parent))
import probe_cleanup as cleanup
from runner_lock import single_runner
from online import w,require
import exchange_pilot as identity
official=root/'target/prepare-development-r26/compute-r26/images/cpu-dev-diag.oci.tar'
pin='sha256:e4a037fe97b11d0f906be1b70d5784ad92ae4d590dbca21ad1f05f931ba36bf5'
platform=identity.platform
student='r44qaabf396'
loop='127.0.0.1'

def key():
    return secrets.token_hex(32)

def addr():
    with socket.socket() as s:
        s.bind((loop,0))
        return '%s:%d'%s.getsockname()

def run_pg(command,*args):
    sp.run([pg/'postgresql/16/bin'/command,'-D',state/'pg',*args],
           env={'LD_LIBRARY_PATH':str(pg/'x86_64-linux-gnu'),'PATH':'/usr/bin:/bin','LANG':'C'},
           check=True,stdout=sp.DEVNULL)

def session_token(session):
    value,=(c.value for c in session.cookies if c.name=='coder_session_token')
    require(bool(value),'missing Coder identity')
    return value


@contextlib.contextmanager
def servers(session,reviewer=None):
    token=session_token(session)
    actors=[(token,session,w.b['coder_uuid'],student)]
    if reviewer is not None:
        me=identity.api(reviewer,platform+'/me')['subject']
        user=identity.api(reviewer,'/api/v2/users/me')
        require(me['is_admin'] is True and me['status']=='active' and user['username']=='r8-admin' and
                user['id']==me['coder_user_id']!=w.b['coder_uuid'],'reviewer is not the platform administrator')
        admin_id=str(uuid.UUID(user['id']))
        actors.append((session_token(reviewer),reviewer,admin_id,user['username']))
    class Coder(http.server.BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            presented=self.headers.get('Coder-Session-Token','')
            matches=[a for a in actors if secrets.compare_digest(presented,a[0])]
            if self.path!='/api/v2/users/me' or len(matches)!=1:
                self.send_error(403)
                return
            _,actor,uid,username=matches[0]
            result=actor.get(identity.base+self.path,timeout=6,allow_redirects=False)
            if result.status_code!=200 or result.json()['id']!=uid or result.json()['username']!=username:
                self.send_error(403)
                return
            self.send_response(200)
            self.send_header('Content-Type','application/json')
            self.end_headers()
            self.wfile.write(result.content)
    with contextlib.ExitStack() as stack:
        if not (state/'pg/PG_VERSION').exists():
            run_pg('initdb','-U','labpolicy','-A','trust','-E','UTF8')
        run_pg('pg_ctl','-o',f"-c listen_addresses='' -k {state}",'-l',state/'db.log','start')
        stack.callback(run_pg,'pg_ctl','stop')
        read,write,lease=key(),key(),key()
        limits=service.Limits(max_archive_bytes=2<<30,max_unpacked_bytes=8<<30,max_layer_bytes=4<<30,max_files=300000)
        settings=service.Settings(state/'artifacts',write,read,limits,2<<30,5<<30,20<<30,86400,86400,0,10,[],None,False,2)
        backend=service.ArtifactService(settings)
        stack.callback(backend.executor.shutdown)
        def serve(srv):
            stack.enter_context(srv)
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            stack.callback(srv.shutdown)
            return 'http://127.0.0.1:'+str(srv.server_port)
        w3=serve(service.IngestServer((loop,0),backend))
        gate=serve(http.server.ThreadingHTTPServer((loop,0),Coder))
        pub,internal=addr(),addr()
        cfg=dict(DATABASE_URL='postgres://labpolicy@/postgres?host='+str(state),CODER_URL=gate,
                 CODER_TOKEN=key(),CSRF_KEY=key(),PERSONAL_IMAGE_W1_TOKEN=lease,
                 PERSONAL_IMAGES_ENABLED='true',PERSONAL_IMAGES_W3_URL=w3,PERSONAL_IMAGES_W3_TOKEN=write,
                 PUBLIC_LISTEN=pub,INTERNAL_LISTEN=internal,ALLOWED_ORIGINS=identity.base)
        if reviewer is not None:
            # Mirror only a verified existing platform administrator in the isolated pilot DB.
            cfg['BOOTSTRAP_ADMIN']=admin_id
        env={'LAB_POLICY_'+k:v for k,v in cfg.items()}
        log=stack.enter_context((state/'policy.log').open('ab'))
        proc=sp.Popen([base/'lab-policy'],env=env,stdout=log,stderr=log)
        stack.callback(proc.wait,15)
        stack.callback(proc.terminate)
        client=stack.enter_context(requests.Session())
        client.trust_env=False
        endpoint='http://'+pub+platform
        for _ in range(120):
            require(proc.poll() is None,'Policy failed to start')
            try:
                denied=client.get(endpoint+'/personal-images',headers={'Coder-Session-Token':key()},timeout=5)
                require(denied.status_code in (401,403),'unscoped session')
                break
            except requests.ConnectionError:time.sleep(.25)
        else:sys.exit('Policy unavailable')
        client.headers.update({'Coder-Session-Token':token})
        def api(path='',method='GET',**kwargs):
            if method!='GET':
                kwargs.setdefault('headers',{})['Idempotency-Key']=str(uuid.uuid4())
            resp=client.request(method,endpoint+'/personal-images'+path,timeout=90,allow_redirects=False,**kwargs)
            require(resp.status_code in (200,201),method+' '+path+' HTTP '+str(resp.status_code))
            return resp.json()
        require(api('/capabilities')['enabled'],'private capability')
        print('PASS private Policy, real Coder session and rejection of unrelated session')
        yield api,env,read,lease

def upload(api):
    name='R57 CPU · '+student
    items=api()['items']
    if not items:
        require(sys.argv[1]=='--upload','missing pilot record')
        item=api('','POST',json=dict(name=name,pool='cpu',source='upload',size_bytes=official.stat().st_size,allow_public=False))
    else:
        item,=items
    require(item['name']==name and item['visibility']=='private' and item['size_bytes']==official.stat().st_size,'pilot drift')
    path='/'+str(uuid.UUID(item['id']))
    if item['status']=='failed':
        require(sys.argv[1]!='--upload','image already uploaded, use --probe')
        require(item.get('digest')==pin and item['id']=='9e51f69c-f8f8-4299-91a6-53177352001b','unexpected failed image')
        if sys.argv[1]=='--retry':
            require(api(path+'/retry','POST',json={})['status']=='checking','retry rejected')
        else:
            return path
    if item['status']=='uploading':
        with official.open('rb') as f:
            off=item['offset']
            f.seek(off)
            while block:=f.read(8<<20):
                data=api(path+'/chunks?offset='+str(off),'PUT',data=block,
                         headers={'Content-Type':'application/octet-stream','X-Chunk-SHA256':hashlib.sha256(block).hexdigest()})
                off+=len(block)
                require(data['offset']==off,'offset mismatch')
                if off%(256<<20)==0:print('uploaded MiB',off>>20)
        item=api(path+'/complete','POST',json={})
    for _ in range(180):
        item=api(path)
        require(item['status'] in ('checking','pending','preparing','ready'),'unexpected status '+item['status'])
        if item.get('digest'):
            require(item['digest']==pin,'manifest mismatch')
            print('PASS private upload and manifest',item['size_bytes'],item['status'])
            return path
        time.sleep(2)
    sys.exit('static validation still pending')

def report_checks(path):
    """Only report known boolean checks from the isolated probe."""
    if not path.is_file() or path.stat().st_size>8192:
        return
    try:
        rows=[line.split(':',1)[1] for line in path.read_text().splitlines()
              if line.startswith('R57_PROBE_JSON:')]
        if len(rows)!=1:
            return
        result=json.loads(rows[0])
        checks=result['checks']
        keys=('shell','python','pip','venv','coder_tini')
        if isinstance(checks,dict):
            print('CPU runtime checks', {k:checks.get(k) is True for k in keys},
                  'Jupyter',result.get('jupyter') is True)
    except (ValueError,KeyError,TypeError,OSError):
        return


def probe(api,path,env,read,lease,execute):
    item=api(path)
    require(item['id']=='9e51f69c-f8f8-4299-91a6-53177352001b' and item['digest']==pin,'unexpected pilot image')
    if item['status'] in ('pending','preparing','ready') and not (state/'probe-namespace.json').exists():
        print({'pending':'运行检查已通过，无需重复检测。',
               'preparing':'已审核，正在准备计算节点，无需重复检测。',
               'ready':'个人镜像已就绪，无需重复检测。'}[item['status']])
        return
    session_id=os.environ.get('LAB_R57_CONSOLE')
    allowed=None
    ns='lab-r57-'+secrets.token_hex(8)
    if session_id:
        import maintenance
        require(session_id==maintenance.token(),'maintenance console changed')
        slots=maintenance.host.slots('lab-r57-'+session_id)
        allowed={cleanup.OLD,maintenance.host.PREVIOUS,*slots}
        cleanup.SUDO=['/usr/bin/python3','-IB',str(maintenance.here/'maintenance.py'),'--ctr']
    if execute:
        require(socket.gethostname().split('.')[0]=='lab-control-01','wrong host')
        record=cleanup.recover(state,item['id'],pin,allowed)
        if session_id and item['status'] in ('checking','failed'):
            used=set(cleanup.ctr('','namespaces','list','-q').split())
            ns=next((value for value in slots if value not in used),None)
            require(ns,'all probe namespaces retained; review before continuing')
    if item['status'] in ('pending','preparing','ready'):
        print('Runtime probe already complete')
        return
    require(item['status'] in ('checking','failed') and item['pool']=='cpu','not a CPU probe')
    runtime=images/'personal-runtime'
    blob=state/'artifacts/blobs'/(pin[7:]+'.oci')
    archive_sha='60894c526e88f718be7aade3572634746b1f51f53911ebda3ed6888ba5135c15'
    with blob.open('rb') as f:
        require(hashlib.file_digest(f,'sha256').hexdigest()==archive_sha,'normalized file changed')
    if item['status']=='failed' and execute:
        item=api(path+'/retry','POST',json={})
        require(item['status']=='checking' and item.get('digest')==pin,'retry rejected')
    with tempfile.TemporaryDirectory(dir=state) as tmp:
        d=Path(tmp)
        def write(name,data,executable=False):
            p=d/name
            p.write_text(data)
            if executable:p.chmod(0o700)
            return str(p)
        # Only this pinned archive in a fresh, non-Kubernetes namespace.
        ctrl=write('ctr',f'''#!/bin/bash
set -euo pipefail
[[ $1 == --namespace && $2 == {ns} ]]
case "$3 $4" in
  "images import") exit 2 ;;
  "images list"|"containers delete"|"run --read-only") ;;
  *) exit 2 ;;
esac
echo "$SECONDS start $3 $4" >> "{d}/steps"
rc=0
run_probe_command() {{
    /usr/bin/timeout --foreground -k 4 48 {shlex.join(cleanup.SUDO)} "$@" </dev/null 2>>"{d}/errors"
}}
if [[ $3 == run ]]; then
    run_probe_command "$@" > "{d}/probe-result" || rc=$?
    /usr/bin/cat "{d}/probe-result"
else
    run_probe_command "$@" || rc=$?
fi
echo "$SECONDS seconds $3 $4 exit=$rc" >> "{d}/steps"
exit "$rc"
''',True)
        sp.run(['/bin/bash','-n',ctrl],check=True)
        token=write('lease',lease)
        internal='http://'+env['LAB_POLICY_INTERNAL_LISTEN']
        cfg=dict(ctr=ctrl,namespace=ns,timeout=56,w2_url=internal,w2_token_file=token,workspace_uid=1000,workspace_gid=1000)
        nodes=['lab-t4-01','lab-t4-02']
        stop=write('no-prepare','#!/bin/sh\nexit 1\n',True)
        settings=dict(env,PATH='/usr/bin:/bin',TMPDIR=tmp,LAB_POLICY_PERSONAL_IMAGE_JOB_ONCE='true',
            LAB_POLICY_PERSONAL_IMAGE_W1_COMMAND=str(runtime/'r57-image-job'),
            LAB_POLICY_PERSONAL_IMAGE_NODES=','.join(nodes),LAB_R57_ALLOWED_NODES=','.join(nodes),
            LAB_R57_W2_URL=internal,LAB_R57_W2_TOKEN_FILE=token,
            LAB_R57_W3_URL=env['LAB_POLICY_PERSONAL_IMAGES_W3_URL'],LAB_R57_W3_TOKEN_FILE=write('read',read),
            LAB_R57_PROBE_HELPER=str(runtime/'r57-probe-helper'),
            LAB_R57_PROBE_CONFIG=write('probe.json',json.dumps(cfg)),
            LAB_R57_NODE_HELPERS=write('targets.json',json.dumps(dict.fromkeys(nodes,stop))))
        for cmd in ('r57-image-job','r57-probe-helper'):
            require(os.access(runtime/cmd,os.X_OK),'missing '+cmd)
        # Confirm the persisted queue before starting a real worker.
        sql="select image_id,action,status,digest from personal_image_jobs where status not in ('done','revoked')"
        rows=sp.check_output([pg/'postgresql/16/bin/psql','-XAt','-h',state,'-U','labpolicy','-d','postgres','-c',sql],
                             env={'LD_LIBRARY_PATH':str(pg/'x86_64-linux-gnu')},text=True).splitlines()
        require(len(rows)==1 and rows[0].split('|')[:2]==[item['id'],'probe'] and rows[0].endswith('|'+pin),'unexpected queue')
        print('PASS persisted single CPU probe, file checksum and queue',rows[0].split('|')[2])
        require(rows[0].split('|')[2]==('failed' if item['status']=='failed' else 'pending'),'unexpected queue status')
        if not execute:
            with requests.Session() as reader:
                reader.trust_env=False
                url=settings['LAB_R57_W3_URL']+'/v1/artifacts/'+item['id']+'/content'
                with reader.get(url,headers={'Authorization':'Bearer '+read},params={'digest':pin},
                                stream=True,timeout=90,allow_redirects=False) as response:
                    require(response.status_code==200,'W3 download')
                    h=hashlib.sha256()
                    for block in response.iter_content(1<<20):h.update(block)
                    require(h.hexdigest()==archive_sha,'W3 download digest mismatch')
            print('PASS read-only W3 artifact download')
            return
        cleanup.ctr('','namespaces','create',ns)
        try:
            record.write_text(json.dumps(dict(namespace=ns,image=item['id'],digest=pin)))
            started=time.monotonic()
            print('Importing verified artifact before the probe timer starts',ns)
            cleanup.ctr(ns,'images','import','--base-name','lab.local/personal','--digests',
                        '--platform','linux/amd64',str(blob),timeout=360)
            ref='lab.local/personal@'+pin
            matches=[r.split()[2] for r in cleanup.ctr(ns,'images','list').splitlines()
                     if r.split() and r.split()[0]==ref]
            require(matches==[pin],'import did not provide the pinned reference')
            print('PASS import',round(time.monotonic()-started,1),'seconds')
            started=time.monotonic()
            sp.run([base/'lab-policy-personal-job'],env=settings,check=True,timeout=340)
            result=api(path)
            print('CPU status',result['status'],'Jupyter',result.get('jupyter'),
                  'job seconds',round(time.monotonic()-started,1))
            require(result['status']=='pending' and result['digest']==pin and result['visibility']=='private',
                    'probe incomplete; approval blocked')
        finally:
            original=sys.exc_info()[1]
            report_checks(d/'probe-result')
            if (d/'steps').exists(): print((d/'steps').read_text().strip())
            if (d/'errors').exists():print((d/'errors').read_text()[-400:])
            try:
                cleanup.finish(record,item['id'],pin)
            except Exception as error:
                print('Cleanup incomplete',ns,str(error)[:240],file=sys.stderr)
                if original is None:
                    raise
        print('PASS runtime probe. Awaiting approval, no workspace started.')

def main():
    with single_runner(state,'probe'):
        run()


def run():
    require(os.geteuid()!=0,'Run as jay1an')
    require(sys.argv[1:] in (['--upload'],['--check'],['--retry'],['--probe']),'expected --upload, --check, --retry or --probe')
    require(w.a['username']==student and w.a['coder_user_id']==w.b['coder_uuid'],'pilot drift')
    require(shutil.disk_usage(state).free>24<<30,'disk budget')
    with official.open('rb') as f:
        require(hashlib.file_digest(f,'sha256').hexdigest()=='44897f3e63736d97c4fb0c1fc8f0ab69d6f063e2ca32c4c31cf9e982dc0b7574','source drift')
    with w.login(w.a) as session:
        require(w.read(session)['status']=='stopped','workspace active')
        with servers(session) as (api,env,read,lease):
            path=upload(api)
            if sys.argv[1]!='--upload':
                probe(api,path,env,read,lease,sys.argv[1]=='--probe')

if __name__=='__main__': sys.exit(main())

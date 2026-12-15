"""Run as jay1an on 01. The root phase owns the freeze until rollback or routing."""
import argparse
import fcntl
import hashlib
import threading
import json
import os
from pathlib import Path
import resource
import runpy
import secrets
import shutil
import signal
import subprocess
import tempfile
import time

here=Path(__file__).resolve().parent
h=runpy.run_path(str(here/'cloud_handoff.py'))
r,c,j,k,check,link=(h[x] for x in ('release','c','jobs','k','check','link'))
t=r['trial']
daily=runpy.run_path(str(here/'cloud_daily.py'))
run=daily['run']
units=['lab-library-r45']+['research-archive-'+x for x in ('watch','verify','security','backup')]
timers=[x+'.timer' for x in units]
containers=['ra-web','ra-app','ra-redis','ra-db']
targets={'operator.py':j['publisher'],'research-archive.cron':Path('/etc/cron.d/research-archive'),
         **{n+'.sh':j['scripts']/(n+'.sh') for n in ('archive-watch','backup','security-report')}}
cron='research-archive.cron'


retry=runpy.run_path(str(here/'cloud_replay.py'))


def remote(retrying=False):
    runtime=(here/'cloud_runtime_target.py').read_text().split("if __name__==")[0]
    state=(here/'cloud_state.py').read_text()
    if retrying:
        state=(here/'cloud_replay.py').read_text()+"\n"+state.replace('    prepare(base)','    preserve(base)\n    prepare(base)')
    return state+'\n'+runtime+'\n'+(here/'cloud_mount.py').read_text()+'\nenable()\n'


def data():
    claim=r['claim']
    _,pv,pvc=c['volume']('data')
    for spec in (pv,pvc):
        spec['accessModes']=['ReadWriteOnce']
    pv['claimRef']['name']=pvc['volumeName']=claim
    pv['local']['path']=str(c['rt']['base']/'live-data')
    return claim,pv,pvc


def verify_mount(claim):
    # Exercise the actual target claim read-only before allowing a writer.
    name='cloud-bind-'+secrets.token_hex(4)
    pod=c['probe'](name)
    data_volume,=[v for v in pod['spec']['volumes'] if v['name']=='data']
    data_volume['persistentVolumeClaim']={'claimName':claim,'readOnly':True}
    k('create','-f','-',stdin=json.dumps(pod))
    try:
        k('wait','--for=condition=Ready','pod/'+name,'--timeout=75s')
        c['verify'](name)
    finally:
        k('delete','pod',name,'--timeout=45s')


def seed_spec(name):
    pod=t['pod_spec'](name,True)
    spec=pod['spec']
    spec['containers']=[x for x in spec['containers'] if x['name'] in ('app','db')]
    for role in spec['containers']:
        role['command']=['sleep','740']
        role['volumeMounts']=[m for m in role['volumeMounts'] if m['name'] not in ('store','datasets','models')]
    spec['volumes']=[x for x in spec['volumes'] if x['name'] in ('app-tmp','db-tmp','socket')]
    spec['volumes'] += [r['volume']('html','app'),r['volume']('db','db')]
    pod['metadata']['labels']['app']='cloud-seed'
    return pod


def empty_state(name):
    for role,path,expected in [('app','/var/www/html',''),('db','/trial','socket')]:
        t['execute'](name,role,['sh','-ec','test -w "$1"; files=$(ls -A "$1"); test "$files" = "$2"',
                                'guard',path,expected])


def transfer(name,dump):
    """Wait for a remote receipt before closing stdin on the exec stream."""
    check(dump.startswith(b'PGDMP') and len(dump)<500*1024**2,'invalid seed input')
    digest=hashlib.sha256(dump).hexdigest()
    script="""set -eu
umask 077
test ! -e /trial/input
head -c "$1" > /trial/incoming
bytes=$(wc -c < /trial/incoming)
sum=$(sha256sum /trial/incoming)
echo "$bytes ${sum%% *}"
test "$bytes" -eq "$1"
test "${sum%% *}" = "$2"
mv /trial/incoming /trial/input
"""
    cmd=t['kubectl']+['exec','-i',name,'-c','db','--','sh','-ec',script,'transfer',str(len(dump)),digest]
    for attempt in range(3):
        with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,bufsize=0) as p:
            timer=threading.Timer(100,p.kill)
            timer.start()
            try:
                left=memoryview(dump)
                while left:
                    n=p.stdin.write(left)
                    if not n:
                        break
                    left=left[n:]
                receipt=p.stdout.readline(160).split()
                p.stdin.close()
                ok=p.wait()==0 and receipt==[str(len(dump)).encode(),digest.encode()]
            except BrokenPipeError:
                ok=False
            finally:
                timer.cancel()
        # Also handle a lost exec acknowledgement after successful rename.
        check_cmd=['sh','-ec','test ! -e /trial/input || sha256sum /trial/input']
        actual=t['execute'](name,'db',check_cmd).split()
        if actual:
            check(actual==[digest.encode(),b'/trial/input'],'database transfer mismatch')
            print('PASS 02 dump SHA-256 and bytes',len(dump),'receipt',ok,flush=True)
            return
        print('Incomplete transfer, retry',attempt+1,flush=True)
    raise RuntimeError('failed to confirm database transfer')


def seed(name,dump,expected,tmp):
    execute=t['execute']
    empty_state(name)
    root=tmp/'_data'
    with (root/'config/zzzzzz-lab-runtime.config.php').open('x') as stream:
        stream.write(r['config'])
    t['stream_tree'](name,root,'/var/www/html')
    execute(name,'app',['php','-l','/var/www/html/config/zzzzzz-lab-runtime.config.php'])
    transfer(name,dump)
    command=r['restore']+'''
psql -XAtw -v ON_ERROR_STOP=1 -d nextcloud -c "$1" >/trial/counts
rm /trial/input
'''
    execute(name,'db',['sh','-ec',command,'restore',daily['cloud']['sql']],timeout=180)
    counts=daily['cloud']['counts'](execute(name,'db',['cat','/trial/counts']))
    check(counts==expected,'restored counts differ')
    print('PASS 02 frozen database restored',counts,flush=True)


def prepare_jobs(base):
    folder=base/'new'
    folder.mkdir()
    j['render'](folder)
    package=base/'runtime'
    package.mkdir()
    for n in ('control02','platform-backup'):
        (package/n).mkdir()
    for f in ('control02/cloud_daily.py','control02/cloud_jobs.py','control02/cloud_rehearsal.py',
              'platform-backup/backup.py'):
        shutil.copyfile(here.parent/f,package/f)
    tool=package/'control02/cloud_daily.py'
    run(['/usr/bin/python3','-IB','-c','import runpy,sys;runpy.run_path(sys.argv[1])',str(tool)])
    for script,mode in [('backup','backup'),('security-report','security')]:
        (folder/(script+'.sh')).write_text('#!/bin/sh\nexec /usr/bin/python3 -IB '+str(tool)+' '+mode+'\n')
    for name,path in targets.items():
        check(path.resolve()==path and path.is_file() and path.stat().st_uid==0 and
              not path.stat().st_mode&0o022,'untrusted job '+name)
        shutil.copy2(path,base/name)
    return folder


def install(path,source):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        if source:
            f.write(source.read_bytes())
        os.fchmod(f.fileno(),path.stat().st_mode&0o777)
        os.fchown(f.fileno(),0,path.stat().st_gid)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)


def inspect(running):
    rows=json.loads(run(['docker','inspect',*containers]))
    check(len(rows)==4,'missing compose container')
    for name,row in zip(containers,rows):
        role=name[3:]
        image=next(d for d,_,n in c['rt']['images'].values() if n==role)
        check(row['Name']=='/'+name and row['Image']==image and
              row['Config']['Labels']['com.docker.compose.project']=='research-archive' and
              row['State']['Running']==running and row['HostConfig']['RestartPolicy']['Name']==
              ('unless-stopped' if running else 'no'),'unexpected '+name+' state')
    volume,=[m for m in rows[1]['Mounts'] if m['Destination']=='/var/www/html' and m['Type']=='volume']
    return Path(volume['Source'])


def wait_jobs():
    for _ in range(60):
        states=run(['systemctl','show','-p','ActiveState','--value',*[x+'.service' for x in units]]).split()
        if states==[b'inactive']*len(units) and b'cron.php' not in run(['docker','top','ra-app']):
            return
        time.sleep(2)
    raise RuntimeError('background tasks busy')


def scale(n):
    k('scale','sts/cloud','--replicas='+str(n))


def rollback(base,activated):
    if activated:
        scale(0)
        for _ in range(90):
            if not k('get','pod','cloud-0','--ignore-not-found','-o','name'):
                break
            time.sleep(2)
        else:
            raise RuntimeError('02 not confirmed stopped. Keep 01 stopped.')
        check(json.loads(k('get','sts/cloud','-o','json'))['spec']['replicas']==0,'02 scale down uncertain')
    for name,path in targets.items():
        if name!=cron:
            install(path,base/name)
    run(['docker','update','--restart=unless-stopped',*containers])
    run(['docker','start','ra-db','ra-redis'])
    for _ in range(60):
        if all(x['State']['Health']['Status']=='healthy' for x in json.loads(run(['docker','inspect','ra-db','ra-redis']))):
            break
        time.sleep(1)
    run(['docker','start','ra-app','ra-web'])
    install(targets[cron],base/cron)
    run(['systemctl','start',*timers])
    inspect(True)
    verify_gateway()
    print('ROLLBACK 01 restored. Leave the 02 state volumes offline for inspection.',flush=True)


def verify_gateway():
    verify=runpy.run_path(str(here.parent/'nextcloud-access.py'))['verify_access']
    for attempt in range(10):
        try:
            verify()
            return
        except RuntimeError:
            if attempt==9:
                raise
            time.sleep(2)


def health(endpoint):
    import http.client
    def connect():
        return http.client.HTTPConnection(endpoint,timeout=25)
    t['check_http'](connect,True)
    check(run(j['occ']+['config:app:get','lab_library','max_file_size']).strip()==b'9223372036854775807',
          'missing upload setting')
    daily['security']()


def quiet():
    queue=daily['nas']/'nextcloud-data/.lab-library-direct-r45'
    check(queue.resolve()==queue and (queue/'jobs').is_dir(),'queue unavailable')
    for path in (queue/'jobs').glob('*.json'):
        check(not path.is_symlink() and json.loads(path.read_bytes())['status'] not in
              ('uploading','ready','publishing'),'unfinished library uploads')
    check(not any(Path('/mnt/nas/.lab-library-stage-r45').iterdir()),'publisher staging busy')


def freeze(base,folder,old,new,endpoint,html,name,tmp):
    activated=False
    exposed=False
    try:
        run(['systemctl','stop',*timers])
        install(targets[cron],None)
        wait_jobs()
        quiet()
        run(['docker','update','--restart=no',*containers])
        print('Stopping 01 cloud traffic for final snapshot',flush=True)
        run(['docker','kill','--signal=QUIT','ra-web'])
        for _ in range(90):
            if run(['docker','inspect','-f','{{.State.Running}}','ra-web']).strip()==b'false':
                break
            time.sleep(1)
        else:
            raise RuntimeError('nginx still draining')
        wait_jobs()
        quiet()
        run(['docker','stop','-t','90','ra-app'])
        check(run(['docker','inspect','-f','{{.State.ExitCode}}','ra-app']).strip()!=b'137','forced app stop')
        dump,meta=daily['snapshot'](html,tmp)
        run(['docker','stop','-t','90','ra-db','ra-redis'])
        inspect(False)
        r['web']['unpack'](tmp/'app',tmp,{'_data'})
        seed(name,dump,meta['counts'],tmp)
        daily['finish'](meta)
        k('delete','pod',name,'--timeout=90s')
        activated=True
        scale(1)
        k('wait','--for=create','pod/cloud-0','--timeout=60s')
        k('wait','--for=condition=Ready','pod/cloud-0','--timeout=150s')
        health(endpoint)
        run(['/usr/bin/python3','-IB',str(folder/'operator.py')])
        for key,path in targets.items():
            if key!=cron:
                install(path,folder/key)
        inspect(False)
        check(link['CURRENT'].resolve()==old and r['service']()==endpoint,'gateway changed')
        daily['b']['atomic'](base/'routing',str(new).encode())
        exposed=True
        try:
            link['switch'](new)
        finally:
            if link['CURRENT'].resolve()==new:
                install(targets[cron],folder/cron)
                run(['systemctl','start',*timers])
        verify_gateway()
        run(['systemctl','start','lab-library-r45.service'],timeout=360)
        run(['systemctl','start','research-archive-backup.service'],timeout=21600)
        check(all(run(['systemctl','is-active',unit]).strip()==b'active' for unit in timers),
              'task timer not active')
        (base/'complete').touch()
        print('PASS new daily backup, publisher, timers and gateway. Cloud now writes on 02.',flush=True)
    except BaseException:
        if not exposed:
            print('Pre-route failure. Checking writer fence before restoring 01.',flush=True)
            rollback(base,activated)
        else:
            print('Routing attempted. Keep 01 Docker stopped. Inspect 02 and gateway.',flush=True)
        raise


def cutover(retrying=False):
    check(os.geteuid()==0 and os.uname().nodename=='lab-control-01','wrong host')
    os.environ['KUBECONFIG']='/etc/kubernetes/admin.conf'
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    with open('/run/lock/lab-cloud-cutover.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        endpoint=h['prepare_api']()
        h['local'](endpoint)
        html=inspect(True)
        daily['b']['check_nas']()
        check(shutil.disk_usage(daily['nas']).free>5*1024**3,'NAS free space below 5 GiB')
        cloud=daily['cloud']
        run(cloud['source']+['exec psql -XAtw -v ON_ERROR_STOP=1 '+cloud['auth']+' -c "$1"',
                             'check','SELECT count(*) FROM public.oc_bruteforce_attempts'])
        quiet()
        verify_gateway()
        if retrying:
            retry['standby'](k)
            retry['rehearse'](k,seed_spec,transfer,t['execute'],daily,r['restore'])
        check(run(['findmnt','-n','-T','/dev/shm','-o','FSTYPE']).strip()==b'tmpfs'
              and shutil.disk_usage('/dev/shm').free>4096*1024**2 and
              not Path('/proc/swaps').read_text().splitlines()[1:],'RAM workspace unavailable')
        check(run(['docker','exec','-u','99','ra-app','php','/var/www/html/occ',
                   'config:app:get','lab_library','max_file_size']).strip()==b'9223372036854775807',
              'upload configuration changed')
        base=Path(tempfile.mkdtemp(prefix='lab-cloud-switch-',dir='/var/lib'))
        print('Recovery records and installed jobs',base,flush=True)
        folder=prepare_jobs(base)
        old=link['CURRENT'].resolve()
        new=link['stage'](old,r['route'](json.loads((old/'caddy.json').read_text()),endpoint))
        (base/'previous').write_text(str(old))
        claim,pv,pvc=data()
        c['ensure']('PersistentVolume',claim,pv)
        c['ensure']('PersistentVolumeClaim',claim,pvc)
        k('wait','--for=jsonpath={.status.phase}=Bound','pvc/'+claim,'--timeout=40s')
        if retrying:
            retry['standby'](k)
        else:
            check(not k('get','sts','cloud','--ignore-not-found','-o','name'),'inspect previous attempt first')
        verify_mount(claim)
        name='cloud-seed-'+secrets.token_hex(4)
        k('create','-f','-',stdin=json.dumps(seed_spec(name)))
        try:
            k('wait','--for=condition=Ready','pod/'+name,'--timeout=90s')
            empty_state(name)
            if not retrying:
                k('create','-f','-',stdin=json.dumps(r['production']()))
            with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp:
                freeze(base,folder,old,new,endpoint,html,name,Path(tmp))
        finally:
            k('delete','pod',name,'--ignore-not-found','--timeout=90s')


def main():
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--apply',action='store_true')
    mode.add_argument('--local',action='store_true',help=argparse.SUPPRESS)
    mode.add_argument('--check-source',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--retry',action='store_true')
    args=parser.parse_args()
    if args.check_source:
        check(os.geteuid()==0 and os.uname().nodename=='lab-control-01','wrong source')
        inspect(True)
        verify_gateway()
        return
    if args.local:
        signal.signal(signal.SIGHUP,signal.SIG_IGN)
        cutover(args.retry)
        return
    check(os.getuid()==1000 and os.uname().nodename=='lab-control-01','run as jay1an on 01')
    runpy.run_path(str(here/'stage.py'))['preflight']()
    h['prepare_api']()
    if args.retry:
        retry['standby'](k)
        subprocess.run(['sudo','/usr/bin/python3','-IB',str(Path(__file__).resolve()),'--check-source'],check=True)
    else:
        check(not k('get','sts','cloud','--ignore-not-found','-o','name'),'inspect previous attempt first')
    subprocess.run(['ssh','-T','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10',
                    'jay1an@192.168.1.206','sudo -n /usr/bin/python3 -IB -'],
                   input=remote(args.retry).encode(),check=True)
    subprocess.run(['sudo','/usr/bin/python3','-IB',str(Path(__file__).resolve()),'--local']+(['--retry'] if args.retry else []),check=True)
    subprocess.run(['/usr/bin/python3','-IB',str(here.parent/'nextcloud-library-verify.py'),
                    '--uploads','absent','--direct'],check=True)


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        import traceback
        frames=[(Path(f.filename).name,f.lineno) for f in traceback.extract_tb(exc.__traceback__)]
        print('Stopped',frames,str(exc) if type(exc)==RuntimeError else type(exc).__name__,flush=True)
        raise SystemExit(1)

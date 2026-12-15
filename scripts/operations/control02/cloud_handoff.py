"""01 offline release preparation. No traffic change, timer change or writer start."""
import argparse
import copy
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

here=Path(__file__).resolve().parent
release=runpy.run_path(str(here/'cloud_release.py'))
jobs=runpy.run_path(str(here/'cloud_jobs.py'))
link=runpy.run_path(str(here.parent/'nextcloud-idp-link.py'))
c,k,check=release['c'],release['k'],release['check']
name='cloud-jobs'


def identities():
    api='rbac.authorization.k8s.io/v1'
    rules=[{'apiGroups':[''],'resources':['pods','pods/log'],'verbs':['get'],'resourceNames':['cloud-0']},
           {'apiGroups':[''],'resources':['pods/exec'],'verbs':['create','get'],'resourceNames':['cloud-0']}]
    ref={'apiGroup':'rbac.authorization.k8s.io','kind':'Role','name':name}
    account={'kind':'ServiceAccount','name':name,'namespace':c['ns']}
    return [('v1','ServiceAccount',{'automountServiceAccountToken':False}),
            (api,'Role',{'rules':rules}),(api,'RoleBinding',{'roleRef':ref,'subjects':[account]})]


def prepare_api():
    c['setup']()
    endpoint=release['standby']()
    for api,kind,body in identities():
        obj={'apiVersion':api,'kind':kind,'metadata':{'name':name,'labels':c['owner']},**body}
        raw=k('get',kind,name,'--ignore-not-found','-o','json')
        if not raw:
            raw=k('create','-f','-','-o','json',stdin=json.dumps(obj))
        state=json.loads(raw)
        check(c['owner'].items()<=state['metadata']['labels'].items() and
              all(state.get(field)==value for field,value in body.items()),'unexpected '+kind)
    check(not k('get','pod','-o','name'),'unexpected workloads')
    return endpoint


def local(endpoint):
    check(os.geteuid()==0 and os.uname().nodename=='lab-control-01','wrong operator')
    os.umask(0o077)
    address,port=endpoint.split(':')
    check(ipaddress.ip_address(address) in ipaddress.ip_network('172.21.0.0/16') and port=='8080',
          'unexpected target')
    old=link['CURRENT'].resolve(strict=True)
    check(link['CURRENT'].is_symlink() and old.parent==link['RELEASES'] and old.stat().st_uid==0,
          'unexpected current release')
    cfg=json.loads((old/'caddy.json').read_text())
    candidate=release['route'](cfg,endpoint)
    with tempfile.TemporaryDirectory(dir=link['RELEASES']) as tmp:
        import grp
        folder=Path(tmp)
        gid=grp.getgrnam('lab-portal-gateway').gr_gid
        os.chown(folder,0,gid)
        folder.chmod(0o750)
        path=folder/'caddy.json'
        path.write_text(json.dumps(candidate))
        os.chown(path,0,gid)
        path.chmod(0o640)
        link['run']('runuser','-u','lab-portal-gateway','--',str(old/'caddy'),'validate','--config',str(path))
    print('PASS Caddy candidate, only upstream changed in temporary copy',endpoint,flush=True)
    for args,expected in [(['get','pods/cloud-0'],True),(['create','pods/cloud-0','--subresource=exec'],True),
                          (['get','secrets'],False),(['create','pods'],False)]:
        p=subprocess.run(jobs['kubectl']+['auth','can-i',*args],capture_output=True,timeout=20)
        check(p.stdout.strip()==(b'yes' if expected else b'no'),'job permissions not confirmed')
    print('PASS job identity restricted to cloud-0',flush=True)
    for unit in ['lab-library-r45','research-archive-watch','research-archive-backup',
                 'research-archive-verify','research-archive-security']:
        check(link['run']('systemctl','is-active',unit+'.timer')=='active','inactive '+unit)
    with tempfile.TemporaryDirectory(dir='/run') as tmp:
        jobs['render'](Path(tmp))
    # Exact production nginx and PHP size/timeout inputs only, no raw config.
    conf=link['run']('/usr/bin/docker','exec','ra-web','nginx','-T')
    import re
    for key in ('client_max_body_size','proxy_read_timeout','proxy_send_timeout','proxy_request_buffering'):
        print(key,sorted(set(re.findall(r'(?m)^\s*'+key+r'\s+([0-9]+[smgkKMG]?|on|off);',conf))))
    print('PHP upload settings',link['run']('/usr/bin/docker','exec','-u','99','ra-app','php','-r',
          'echo json_encode([ini_get("upload_max_filesize"),ini_get("post_max_size"),ini_get("memory_limit")]);'))
    print('PASS offline handoff checks. No cutover, no task changes.')


def prepare_trial(pod):
    spec=pod['spec']
    volumes={v['name']:v for v in spec['volumes']}
    check(all(volumes[key].get('emptyDir',{}).get('medium')=='Memory'
              for key in ('store','db','html')),'disallow non-temporary handoff')
    check(all(v['persistentVolumeClaim']['readOnly'] and v['name'] in ('datasets','models')
              for v in volumes.values() if 'persistentVolumeClaim' in v),'production mount in trial')
    roles={container['name']:container for container in spec['containers']}
    release['candidate_apache'](roles)
    script=release['web']['db_script']
    counts=script[script.index('echo counts >'):]
    roles['db']['command'][-1]=('while [ ! -e /trial/input ]; do sleep 1; done\n'+
        release['restore']+'export PGDATABASE=nextcloud\n'+counts)
    roles['web']['command'][-1]=("cat >/tmp/nginx.conf <<'END'\n"+
        release['proxy'].replace('listen 8080;', 'listen 127.0.0.1:8080;')+
        "END\nexec nginx -c /tmp/nginx.conf")


def configure_trial(name):
    settings=runpy.run_path(str(here/'cloud_uploads.py'))
    def occ(*args):
        return release['trial']['execute'](name,'app',
            ['env','PGHOST=/trial/socket','php','/var/www/html/occ',*args]).decode()
    settings['configure'](occ)


def upload(fetch,token):
    from urllib.parse import urlencode
    import secrets
    import re
    def post(path,data):
        form=isinstance(data,dict)
        headers={'requesttoken':token,'X-Requested-With':'XMLHttpRequest',
                 'Content-Type':'application/x-www-form-urlencoded' if form else 'application/octet-stream'}
        status,_,result=fetch('/apps/lab_library/api/'+path,'POST',headers,
                              urlencode(data).encode() if form else data)
        check(status==200,'private upload failed HTTP '+str(status))
        return json.loads(result)
    # Send only a small final part. Nothing in this job is ever published.
    for library in ('datasets','models'):
        chunk=5242880
        index=2**40//chunk+1
        size=index*chunk+13
        init=post('init',dict(library=library,path='',name='large-'+secrets.token_hex(8)+'.bin',size=size))
        job=init['job_id']
        check(re.fullmatch('[a-f0-9]{32}',job) and init['chunk_size']==chunk,'invalid large job')
        result=post('chunk?job_id='+job+'&index='+str(index),b'x'*13)
        check(result.get('received')==1 and result.get('chunks')==index+1,'large offset rejected')
        print('PASS',library,'over 1 TiB declared, 13 bytes sent at final offset',flush=True)
    for library,size in [('datasets',5*1024**2+13),('models',4097)]:
        body=secrets.token_bytes(size)
        init=post('init',dict(library=library,path='',name='isolated-'+secrets.token_hex(8)+'.bin',
                             size=size,sha256=hashlib.sha256(body).hexdigest()))
        job=init['job_id']
        chunk=init['chunk_size']
        check(re.fullmatch('[a-f0-9]{32}',job) and 65536<=chunk<=32*1024**2,'unexpected upload response')
        for i,start in enumerate(range(0,size,chunk)):
            post('chunk?job_id='+job+'&index='+str(i),body[start:start+chunk])
        check(post('complete',{'job_id':job}).get('status')=='ready','assembly failed')
        print('PASS isolated upload with digest',library,size,'bytes. No publisher.',flush=True)


def candidate_trial():
    conf=release['config']+"\n$CONFIG['appstoreenabled']=false;\n$CONFIG['updatechecker']=false;\n"
    release['trial']['restored']({'prepare':prepare_trial,'config':conf,
                                   'before_start':configure_trial,'upload':upload})
    print('PASS isolated role, web and upload checks. 01 is still authoritative.')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--local')
    parser.add_argument('--cluster-only',action='store_true')
    args=parser.parse_args()
    try:
        if args.local:
            local(args.local)
        else:
            endpoint=prepare_api()
            if not args.cluster_only:
                print('01 sudo required to validate private gateway and job files',flush=True)
                subprocess.run(['sudo','/usr/bin/python3','-IB',str(Path(__file__).resolve()),
                                '--local',endpoint],check=True)
                candidate_trial()
    except Exception as exc:
        import traceback
        f=traceback.extract_tb(exc.__traceback__)[-1]
        print('Stopped',f.name,f.lineno,str(exc) if type(exc)==RuntimeError else type(exc).__name__)
        raise SystemExit(1)

#!/usr/bin/env python3
"""Joint Runtime/Home host step. Plan by default; keep all existing data."""
import argparse
import base64
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import stat
import subprocess
import time
import urllib.request

import yaml

import control_ops as ops

UNITS = ['lab-storage-internal-tunnel', 'lab-storage-executor', 'lab-storage-runner']


def private(path, data, uid=None, gid=None):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    path.chmod(0o600)
    if uid is not None:
        os.chown(path, uid, gid)


def install_directory(path, mode):
    """mkdir respects umask; set the reviewed mode explicitly after creation."""
    path=Path(path)
    if not path.exists():
        path.mkdir(mode=mode)
        path.chmod(mode)


def check(bundle, plan):
    if len(plan['images']) != 1 or plan['images'][0]['name'] != 'lab-runtime':
        raise ValueError('only the replacement Runtime image may be imported')
    ops.image_check(bundle, plan['images'][0])
    cfg = ops.load(bundle, 'manifests/executor.json')
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,80}',plan['release_name']):
        raise ValueError('invalid storage release name')
    immutable_helper='/opt/lab-storage/releases/'+plan['release_name']+'/quota-helper'
    if cfg['helper'] not in ('/opt/lab-storage/releases/current/quota-helper',immutable_helper):
        raise ValueError('quota helper is outside the reviewed release')
    # The preflight deliberately rejects symlinks in every helper ancestor.
    # Keep ExecStart's root-owned current link, but pin the privileged helper.
    cfg['helper']=immutable_helper
    if (cfg['storage']['storage_root'] != '/data/lab-storage-platform' or
            cfg['storage']['nfs_server'] != '10.0.0.179' or cfg['applyPublicClaims']):
        raise ValueError('unexpected storage scope')
    if cfg['runner']['endpoint'] != 'http://127.0.0.1:18100':
        raise ValueError('runner must use the dedicated loopback endpoint')
    if cfg['nfsExport']['exportsFile'] != '/etc/exports.d/lab-storage.exports':
        raise ValueError('unexpected export fragment')
    if set(plan['owners']) != {'ef9e04e7-5ecd-4248-8d0f-00eaf4a11286', '913005cc-de2e-4ecc-a987-8dd770bcaf98'}:
        raise ValueError('wrong pilot owners')
    for binary in ('lab-runtime', 'quota-helper'):
        head = (bundle/'bin'/binary).read_bytes()[:20]
        if head[:6] != b'\x7fELF\x02\x01' or int.from_bytes(head[18:20], 'little') != 62:
            raise ValueError('wrong binary architecture')
    objects = [x for x in yaml.safe_load_all((bundle/'manifests/storage-rbac.yaml').read_text()) if x]
    if len(objects) != 7:
        raise ValueError('unexpected storage RBAC count')
    for obj in objects:
        namespace = obj['metadata'].get('namespace')
        if namespace and namespace not in ['lab-candidate-r8', *['coder-u-'+u for u in plan['owners']]]:
            raise ValueError('storage RBAC outside the pilot')
        if obj['kind'] in ('Role', 'ClusterRole'):
            for rule in obj['rules']:
                if '*' in rule['verbs'] or '*' in rule['resources'] or 'secrets' in rule['resources']:
                    raise ValueError('storage RBAC is broader than approved')
    return cfg


def control(bundle, plan, runtime_only=False):
    ops.ENV['KUBECONFIG'] = plan['operator_kubeconfig']
    d = ops.kube('-n', 'lab-runtime-system', 'get', 'deployment', 'lab-runtime')
    c = next(x for x in d['spec']['template']['spec']['containers'] if x['name']=='lab-runtime')
    if c['image'] not in (plan['previous_runtime_image'], plan['images'][0]['image']):
        raise ValueError('Runtime was changed outside this plan')
    if '--pilot-owners='+','.join(plan['owners']) not in c['args']:
        raise ValueError('Runtime pilot restriction changed')
    patch = {'spec':{'replicas':1,'template':{'spec':{'containers':[{'name':'lab-runtime', 'image':plan['images'][0]['image']}]}}}}
    private(bundle/'manifests/runtime-patch.json', json.dumps(patch))
    ops.run(['kubectl','-n','lab-runtime-system','patch','deployment','lab-runtime','--type=strategic',
             '--patch-file',bundle/'manifests/runtime-patch.json'])
    ops.run(['kubectl','-n','lab-runtime-system','rollout','status','deployment/lab-runtime','--timeout=100s'])
    # This must be a real controller report, never an INSERT/handwritten ready.
    ops.runtime_evidence(bundle, plan['owners'])
    if runtime_only:
        print(json.dumps({'runtime_ready':True,'namespaces_ready':2,'storage_started':False}))
        return
    ops.run(['kubectl','apply','-f',bundle/'manifests/storage-rbac.yaml'])
    token_secret = {'apiVersion':'v1','kind':'Secret','type':'kubernetes.io/service-account-token',
                    'metadata':{'name':'lab-storage-executor-token','namespace':'lab-candidate-r8',
                                'annotations':{'kubernetes.io/service-account.name':'lab-storage-executor'}}}
    private(bundle/'manifests/storage-token-secret.yaml', yaml.safe_dump(token_secret))
    ops.run(['kubectl','apply','-f',bundle/'manifests/storage-token-secret.yaml'])
    for _ in range(30):
        secret = ops.kube('-n','lab-candidate-r8','get','secret','lab-storage-executor-token')
        if 'token' in secret.get('data',{}):
            break
        time.sleep(1)
    else:
        raise RuntimeError('storage service account token is not ready')
    view = json.loads(ops.run(['kubectl','config','view','--minify','-o','json']))
    server = view['clusters'][0]['cluster']['server']
    if server != plan['kubernetes_server']:
        raise ValueError('unexpected Kubernetes server')
    kubeconfig = {'apiVersion':'v1','kind':'Config','current-context':'storage',
                  'clusters':[{'name':'pilot','cluster':{'server':server,'certificate-authority-data':secret['data']['ca.crt']}}],
                  'users':[{'name':'lab-storage-executor','user':{'token':base64.b64decode(secret['data']['token']).decode()}}],
                  'contexts':[{'name':'storage','context':{'cluster':'pilot','user':'lab-storage-executor'}}]}
    private(bundle/'private/kubeconfig',json.dumps(kubeconfig))
    storage_token = base64.b64decode(ops.kube('-n','lab-policy','get','secret','lab-policy-tokens')['data']['storage'])
    if len(storage_token) < 24:
        raise ValueError('invalid storage role token')
    private(bundle/'private/runner-token',storage_token)
    if not (bundle/'private/executor-token').exists():
        private(bundle/'private/executor-token',secrets.token_urlsafe(32))
    for verb, resource, namespace, wanted in [('create','persistentvolumeclaims','coder-u-'+plan['owners'][0],'yes'),
                                              ('create','persistentvolumeclaims','coder-u-'+plan['owners'][1],'yes'),
                                              ('create','namespaces',None,'no'),('get','secrets','lab-policy','no')]:
        argv=['kubectl','--kubeconfig',bundle/'private/kubeconfig','auth','can-i',verb,resource]
        if namespace: argv+=['-n',namespace]
        response=subprocess.run([str(x) for x in argv],env=ops.ENV,capture_output=True,text=True)
        if response.stdout.strip() != wanted:
            raise ValueError('storage credential permission does not match its role')
    ops.save(bundle,'control-ready.json',{'namespaces_ready':2,'storage_rbac_applied':True,
                                        'credential_is_storage_service_account':True,'admin_credential_copied':False})


def status(bundle, plan):
    ops.ENV['KUBECONFIG'] = plan['operator_kubeconfig']
    token = base64.b64decode(ops.kube('-n','lab-policy','get','secret','lab-policy-tokens')['data']['runtime']).decode()
    ip = ops.kube('-n','lab-policy','get','service','lab-policy-internal')['spec']['clusterIP']
    request = urllib.request.Request('http://'+ip+':8100/internal/v1/runtime/desired-state',headers={'Authorization':'Bearer '+token})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),ops.NoRedirect())
    with opener.open(request,timeout=5) as response: state=json.load(response)
    return {'users':[{'owner':u['user_id'],'namespace_ready':u.get('namespace_ready'),
                      'home_ready':u['home']['ready'],'home':u['home'],'home_target_bytes':u['quota']['home_storage_bytes']}
                     for u in state['users'] if u['user_id'] in plan['owners']]}


def as_operator(bundle, plan, phase):
    user=pwd.getpwuid(bundle.stat().st_uid).pw_name
    argv=['runuser','-u',user,'--','python3',bundle/'tools/home_ops.py',
          '--bundle',bundle,'--phase',phase,'--execute']
    result=subprocess.run([str(x) for x in argv],env=ops.ENV,capture_output=True)
    if result.returncode:
        ops.save(bundle,phase+'-failure.json',{'stdout':result.stdout.decode(errors='replace')[-8000:],
                                             'stderr':result.stderr.decode(errors='replace')[-8000:]})
        raise RuntimeError(phase+' phase failed; see private evidence/'+phase+'-failure.json')
    return result.stdout


def host(bundle, plan, cfg):
    if plan.get('home_blocked_reason'):
        raise ValueError('Home installation blocked: '+plan['home_blocked_reason'])
    if os.geteuid()!=0:
        raise ValueError('use terminal sudo for the host step')
    mount=json.loads(ops.run(['findmnt','-J','-o','SOURCE,FSTYPE,OPTIONS','/data']))['filesystems'][0]
    uuid=ops.run(['blkid','-s','UUID','-o','value',mount['source']]).decode().strip()
    if (mount['fstype']!='ext4' or 'prjquota' not in mount['options'].split(',') or
            uuid!=cfg['storage']['filesystem_uuid'] or mount['source']!=cfg['device']):
        raise ValueError('data filesystem does not match reviewed storage configuration')
    for path in ['/data/lab-storage-platform','/var/lib/lab-storage','/etc/lab-storage']:
        p=Path(path)
        if p.is_symlink() or (p.exists() and (not p.is_dir() or p.stat().st_uid!=0)):
            raise ValueError('unexpected storage path ownership')
    existing=Path('/etc/lab-storage/executor.json')
    if existing.exists():
        saved=json.loads(existing.read_text())
        if saved.get('helper')=='/opt/lab-storage/releases/current/quota-helper':
            saved['helper']=cfg['helper']
        if saved!=cfg:
            raise ValueError('existing executor config differs; review instead of overwriting')
    fragment=Path(cfg['nfsExport']['exportsFile'])
    if fragment.exists() and (fragment.is_symlink() or '# BEGIN lab-storage managed exports' not in fragment.read_text()):
        raise ValueError('existing export fragment is not managed by this executor')
    print('1/4 importing the corrected Runtime image',flush=True)
    ops.import_images(bundle,plan)
    print('2/4 waiting for real NamespaceReady, then installing scoped storage permissions',flush=True)
    as_operator(bundle,plan,'control')
    print('3/4 installing the storage executor and its private configuration',flush=True)
    for path,mode in [('/data/lab-storage-platform',0o755),('/var/lib/lab-storage',0o700),('/etc/lab-storage',0o700)]:
        install_directory(path,mode)
    release=Path('/opt/lab-storage/releases')/plan['release_name']
    if not release.exists():
        ops.run(['sh',bundle/'payload/deploy/storage/candidate/install.sh','--source',bundle/'payload',
                 '--helper',bundle/'bin/quota-helper','--ref',plan['release_name'],'--execute'])
    elif not (release/'lab-storagectl').exists():
        raise ValueError('incomplete existing release; inspect before retrying')
    if Path('/opt/lab-storage/releases/current').resolve() != release:
        raise ValueError('unexpected installed current release')
    private(existing,json.dumps(cfg,indent=2),0,0)
    for source,dest in [('kubeconfig','kubeconfig'),('runner-token','runner-token'),('executor-token','token')]:
        private(Path('/etc/lab-storage')/dest,(bundle/'private'/source).read_bytes(),0,0)
    for unit in ['lab-storage-executor','lab-storage-runner']:
        dropin=Path('/etc/systemd/system')/(unit+'.service.d')/'r14h-host.conf'
        dropin.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
        shutil.copyfile(bundle/'manifests/storage-host.conf',dropin);dropin.chmod(0o644)
    probe=subprocess.run([str(release/'lab-storagectl'),'--config','/etc/lab-storage/executor.json','verify'],
                         env=ops.ENV,capture_output=True,text=True)
    try:
        verify=json.loads(probe.stdout)
    except ValueError:
        ops.save(bundle,'host-quota-failure.json',{'stdout':probe.stdout[-4000:],'stderr':probe.stderr[-4000:]})
        raise RuntimeError('quota preflight did not return a report; see host-quota-failure.json') from None
    ops.save(bundle,'host-quota-ready.json',verify)
    if probe.returncode or not verify['hostQuotaReady']:
        raise RuntimeError('real quota preflight: '+'; '.join(verify.get('blockers') or ['failed']))
    ops.run(['systemctl','daemon-reload'])
    print('4/4 starting the executor and processing the existing Home task',flush=True)
    ops.run(['systemctl','enable','--now',*UNITS])
    finish_home(bundle,plan,cfg,release)


def resume_home(bundle,plan,cfg):
    if plan.get('home_blocked_reason'):
        raise ValueError('Home installation blocked: '+plan['home_blocked_reason'])
    if os.geteuid()!=0:
        raise ValueError('terminal sudo is required for the directory correction')
    path=Path(cfg['storage']['storage_root'])
    metadata=path.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid!=0 or stat.S_IMODE(metadata.st_mode) not in (0o700,0o755):
        raise ValueError('unexpected dedicated storage root; refusing permission changes')
    path.chmod(0o755)  # The reviewed storage contract requires this exact root mode.
    ops.save(bundle,'directory-mode-corrected.json',{'path':str(path),'mode':'0755','recursive':False})
    ops.run(['systemctl','start',*UNITS])
    print('corrected the dedicated directory; retrying through the normal Portal API',flush=True)
    as_operator(bundle,plan,'retry')
    finish_home(bundle,plan,cfg,Path('/opt/lab-storage/releases')/plan['release_name'])


def update_executor(bundle,plan,cfg):
    if os.geteuid()!=0:
        raise ValueError('terminal sudo is required to update the executor')
    name=plan.get('executor_update_release_name','')
    if not re.fullmatch(r'r14l-[0-9a-f]{7,40}',name) or not plan.get('adapter_live_checks_passed'):
        raise ValueError('a reviewed executor update has not been prepared')
    release=Path('/opt/lab-storage/releases')/name
    previous=Path('/opt/lab-storage/releases')/plan['release_name']
    if Path('/opt/lab-storage/releases/current').resolve() not in (previous,release):
        raise ValueError('current executor changed outside this update')
    if json.loads(Path('/etc/lab-storage/executor.json').read_text())!=cfg:
        raise ValueError('installed configuration differs; refusing to overwrite it')
    # Freeze these two candidate daemons while switching their code. Keep the
    # tunnel, shared NFS, config, credentials, registry, PV/PVC and files intact.
    ops.run(['systemctl','stop','lab-storage-runner','lab-storage-executor'])
    if not release.exists():
        ops.run(['sh',bundle/'payload/deploy/storage/candidate/install.sh','--source',bundle/'payload',
                 '--helper',bundle/'bin/quota-helper','--ref',name,'--execute'])
    if not (release/'lab-storagectl').exists() or Path('/opt/lab-storage/releases/current').resolve()!=release:
        raise ValueError('executor update did not install the expected release')
    ops.run(['systemctl','daemon-reload'])
    ops.run(['systemctl','start','lab-storage-executor','lab-storage-runner'])
    ops.save(bundle,'executor-updated.json',{'release':str(release),'source_ref':plan['executor_update_source_ref'],
                                          'runtime_changed':False,'configuration_changed':False,
                                          'credentials_changed':False,'files_deleted':False})
    print('executor updated; retrying the reviewed Home request through the Portal API',flush=True)
    as_operator(bundle,plan,'retry')
    finish_home(bundle,plan,cfg,release)


def finish_home(bundle,plan,cfg,release):
    for _ in range(40):
        result=json.loads(as_operator(bundle,plan,'status'))
        if any(u['owner']==plan['pending_home_owner'] and u['home_ready'] for u in result['users']):
            bindings=json.loads(ops.run([release/'lab-storagectl','--config','/etc/lab-storage/executor.json','bindings']))
            quotas=[]
            for row in bindings['managed']:
                if row['coder_user_id']!=plan['pending_home_owner'] or row['state']!='READY':
                    continue
                q=json.loads(ops.run([release/'quota-helper','get',cfg['device'],str(row['project_id'])]))
                if q['blocks']*1024 != row['quota_mib']*(1<<20):
                    raise RuntimeError('kernel hard quota differs from the registered limit')
                quotas.append({'owner':row['coder_user_id'],'uid':row['uid'],'project_id':row['project_id'],
                               'hard_limit_bytes':q['blocks']*1024,'kernel_readback':True})
            if not quotas:
                raise RuntimeError('the ready Home has no matching executor binding')
            ops.save(bundle,'home-ready.json',{'status':result,'kernel_quotas':quotas})
            ops.save(bundle,'host-executed.json',{'runtime_ready':True,'storage_installed':True,
                                               'existing_home_task_completed':True,'gateway_changed':False})
            print(json.dumps({'runtime_ready':True,'home_ready':True,'kernel_quota_verified':True}),flush=True)
            return
        time.sleep(3)
    raise RuntimeError('services started, but Home has not reported ready; retain data and inspect evidence')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle',type=Path,required=True)
    parser.add_argument('--phase',choices=['host','import','runtime','control','status','resume','retry','update'],default='host')
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args();os.umask(0o077)
    b=args.bundle.resolve();plan=ops.load(b,'PLAN.json');cfg=check(b,plan)
    if args.execute and args.phase in ('runtime','control','host','resume','update') and plan.get('runtime_blocked_reason'):
        raise ValueError('Runtime update blocked: '+plan['runtime_blocked_reason'])
    if not args.execute:
        print(json.dumps({'preflight':True,'executed':False,'images':1,'storage_root':cfg['storage']['storage_root'],
                          'gateway_changed':False,'namespaces_must_report_ready_before_storage':True,
                          'home_blocked':bool(plan.get('home_blocked_reason'))}))
    elif args.phase=='import':ops.import_images(b,plan)
    elif args.phase=='runtime':control(b,plan,runtime_only=True)
    elif args.phase=='control':control(b,plan)
    elif args.phase=='status':print(json.dumps(status(b,plan)))
    elif args.phase=='retry':
        result=ops.run(['python3',b/'tools/retry-home.py','--bundle',b,'--retry'])
        print(result.decode().strip())
    else:
        try:
            if args.phase=='update':update_executor(b,plan,cfg)
            elif args.phase=='resume':resume_home(b,plan,cfg)
            else:host(b,plan,cfg)
        except Exception as error:
            if os.geteuid()==0:
                units={}
                for unit in UNITS:
                    result=subprocess.run(['journalctl','-u',unit,'--since','10 minutes ago',
                                           '--no-pager','-n','60'],env=ops.ENV,capture_output=True,text=True)
                    units[unit]=result.stdout[-12000:]
                ops.save(b,'host-failure.json',{'error':str(error),'unit_logs':units,
                                              'data_deleted':False})
            raise


if __name__=='__main__':
    try:
        main()
    except Exception as error:
        # Never print a secret response or connection credential in a traceback.
        print('Home stage stopped: '+str(error),flush=True)
        raise SystemExit(1) from None

#!/usr/bin/env python3
"""Operate the reviewed R14 control bundle; default is read-only preflight.

Storage execution, admission, templates and the host gateway are separate stages.
Credentials stay in memory or private files and never appear in command arguments.
"""
import argparse
import base64
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tarfile
import time
import urllib.parse
import urllib.request

import yaml

ENV = {k: v for k, v in os.environ.items()
       if k.lower() not in ('http_proxy', 'https_proxy', 'all_proxy')}


def run(argv, **kwargs):
    result = subprocess.run([str(x) for x in argv], env=ENV, capture_output=True, **kwargs)
    if result.returncode:
        # A failed command may have handled a Secret or a connection URL.
        raise RuntimeError('command failed: ' + ' '.join(str(x) for x in argv[:3]))
    return result.stdout


def kube(*args):
    return json.loads(run(['kubectl', *args, '-o', 'json']))


def save(bundle, name, value):
    path = bundle / 'evidence' / name
    path.write_text(json.dumps(value, indent=2) + '\n')
    path.chmod(0o600)
    if os.geteuid() == 0:
        st = bundle.stat()
        os.chown(path, st.st_uid, st.st_gid)


def load(bundle, name):
    return json.loads((bundle / name).read_text())


def image_check(bundle, row):
    path = Path(row['archive']).resolve()
    if path.parent != (bundle / 'images').resolve():
        raise ValueError('image archive outside bundle')
    if not re.fullmatch(r'sha256:[a-f0-9]{64}', row['manifest_digest']):
        raise ValueError('invalid image digest')
    if row['image'] != 'localhost/' + row['name'] + '@' + row['manifest_digest']:
        raise ValueError('image name does not match manifest')
    with tarfile.open(path) as archive:
        index = json.load(archive.extractfile('index.json'))
        if len(index['manifests']) != 1 or index['manifests'][0]['digest'] != row['manifest_digest']:
            raise ValueError('unexpected OCI index')
        raw = archive.extractfile('blobs/sha256/' + row['manifest_digest'][7:]).read()
        if hashlib.sha256(raw).hexdigest() != row['manifest_digest'][7:]:
            raise ValueError('manifest digest mismatch')
        manifest = json.loads(raw)
        config = json.load(archive.extractfile('blobs/sha256/' + manifest['config']['digest'][7:]))
        if (config['os'], config['architecture']) != ('linux', 'amd64'):
            raise ValueError('unexpected image architecture')
        if config['config']['User'] != '65532:65532':
            raise ValueError('unexpected image user')
        if config['config']['Entrypoint'] != ['/usr/local/bin/' + row['name']]:
            raise ValueError('unexpected entrypoint')


def preflight(bundle):
    plan = load(bundle, 'PLAN.json')
    if plan.get('apply_blocked_reason'):
        raise ValueError('deployment paused: ' + plan['apply_blocked_reason'])
    if plan['stage'] != 'control-plane-only' or len(plan['pilot_owners']) != 2:
        raise ValueError('wrong operation scope')
    for key in ('storage_executor_installed', 'home_data_directories_created',
                'admission_enabled', 'templates_published', 'gateway_changed'):
        if plan[key]:
            raise ValueError('unexpected expanded scope: ' + key)
    if {r['name'] for r in plan['images']} != {'lab-policy', 'lab-runtime'}:
        raise ValueError('unexpected images')
    for row in plan['images']:
        image_check(bundle, row)
    objects = [x for x in yaml.safe_load_all((bundle / 'manifests/runtime.yaml').read_text()) if x]
    if len(objects) != 13 or any('Webhook' in x['kind'] or 'Admission' in x['kind'] for x in objects):
        raise ValueError('unexpected runtime object set')
    deployment = next(x for x in objects if x['kind'] == 'Deployment')
    spec = deployment['spec']['template']['spec']
    if spec['nodeSelector']['kubernetes.io/hostname'] != 'lab-control-01':
        raise ValueError('runtime must use the node receiving the image')
    if '--pilot-owners=' + ','.join(plan['pilot_owners']) not in spec['containers'][0]['args']:
        raise ValueError('pilot owner scope missing')
    images = {x['name']: x['image'] for x in plan['images']}
    if spec['containers'][0]['image'] != images['lab-runtime']:
        raise ValueError('wrong runtime image')
    run(['openssl', 'verify', '-CAfile', bundle/'tls/ca.crt', '-verify_hostname',
         'lab-runtime.lab-runtime-system.svc', bundle/'tls/tls.crt'])
    current = kube('-n', 'lab-policy', 'get', 'deployment', 'lab-policy')
    before = load(bundle, 'evidence/policy-before.json')
    if current['metadata']['uid'] != before['metadata']['uid']:
        raise ValueError('policy identity changed; review again')
    current_image = current['spec']['template']['spec']['containers'][0]['image']
    old_image = before['spec']['template']['spec']['containers'][0]['image']
    if current_image not in (old_image, images['lab-policy']):
        raise ValueError('policy image changed outside this plan')
    portal = kube('-n', 'lab-portal-candidate', 'get', 'deployment', 'lab-portal-candidate')
    old_portal = load(bundle, 'evidence/portal-before.json')
    if portal['metadata']['uid'] != old_portal['metadata']['uid']:
        raise ValueError('portal identity changed; review again')
    identity = next(v for v in portal['spec']['template']['spec']['volumes'] if v['name']=='portal-site')
    if identity['projected']['sources'][1]['configMap']['name'] != 'lab-portal-identity':
        raise ValueError('portal identity volume changed')
    old_volume = next(v for v in old_portal['spec']['template']['spec']['volumes'] if v['name']=='portal-site')
    old_static = old_volume['projected']['sources'][0]['configMap']['name']
    if identity['projected']['sources'][0]['configMap']['name'] not in (old_static, plan['portal_configmap']):
        raise ValueError('portal static source changed outside this plan')
    return plan


def import_images(bundle, plan):
    if os.geteuid() != 0:
        raise ValueError('image import requires terminal sudo')
    rows = []
    for row in plan['images']:
        run(['ctr', '--namespace', 'k8s.io', 'images', 'import', '--local',
             '--platform', 'linux/amd64', '--digests', '--base-name',
             'localhost/' + row['name'], row['archive']])
        listing = run(['ctr', '--namespace', 'k8s.io', 'images', 'list']).decode()
        found = any(parts[0] == row['image'] and parts[2] == row['manifest_digest']
                    for line in listing.splitlines() if len(parts := line.split()) >= 3)
        if not found:
            raise RuntimeError('import did not expose the exact manifest alias')
        rows.append({'name': row['name'], 'image': row['image'], 'imported': True})
    save(bundle, 'imported.json', {'images': rows, 'gateway_changed': False})
    print(json.dumps({'imported': True, 'count': len(rows), 'gateway_changed': False}))


def backup_policy(bundle):
    dump = bundle / 'private/policy-before.dump'
    # An interrupted deployment keeps its original verified backup.
    if dump.exists():
        if not (bundle/'evidence/backup-verified.json').exists():
            raise ValueError('unverified existing backup; inspect it before retrying')
        return
    policy = kube('-n', 'lab-policy', 'get', 'deployment', 'lab-policy')
    c = next(c for c in policy['spec']['template']['spec']['containers'] if c['name']=='lab-policy')
    ref = next(e for e in c['env'] if e['name']=='LAB_POLICY_DATABASE_URL')['valueFrom']['secretKeyRef']
    secret = kube('-n', 'lab-policy', 'get', 'secret', ref['name'])
    url = urllib.parse.urlsplit(base64.b64decode(secret['data'][ref['key']]).decode())
    if (url.scheme not in ('postgres', 'postgresql') or url.port != 5432 or
            url.hostname != 'postgres.lab-candidate-r8.svc.cluster.local'):
        raise ValueError('unexpected Policy database destination')
    user, password = urllib.parse.unquote(url.username), urllib.parse.unquote(url.password)
    database = urllib.parse.unquote(url.path.lstrip('/'))
    if any('\n' in x or '\r' in x for x in (user, password, database)):
        raise ValueError('invalid database credential format')
    def esc(v):
        return v.replace('\\', '\\\\').replace(':', '\\:')
    pgpass = ':'.join(esc(x) for x in ('127.0.0.1', '5432', database, user, password)) + '\n'
    script = ('set -eu; umask 077; r14_backup_dir=$(mktemp -d /tmp/r14-backup.XXXXXX); '
              'trap \'rm -rf "$r14_backup_dir"\' EXIT HUP INT TERM; '
              'cat > "$r14_backup_dir/pgpass"; '
              'PGPASSFILE="$r14_backup_dir/pgpass" pg_dump -h 127.0.0.1 -p 5432 -U ' +
              shlex.quote(user) + ' -d ' + shlex.quote(database) + ' -Fc')
    dump.parent.mkdir(mode=0o700, exist_ok=True)
    with dump.open('xb') as output:
        proc = subprocess.run(['kubectl', '-n', 'lab-candidate-r8', 'exec', '-i', 'postgres-0',
                               '--', 'sh', '-c', script], input=pgpass.encode(), stdout=output,
                              stderr=subprocess.PIPE, env=ENV)
    if proc.returncode:
        raise RuntimeError('Policy backup failed; no migrations were started')
    verify_backup(bundle, dump)


def verify_backup(bundle, dump):
    # Use the matching PG tool already running in the candidate database Pod.
    # The host's unpacked pg_restore may not have its shared libraries installed.
    listing = run(['kubectl', '-n', 'lab-candidate-r8', 'exec', '-i', 'postgres-0',
                   '--', 'pg_restore', '--list'], input=dump.read_bytes())
    if not all(b'TABLE public ' + name in listing for name in (b'subjects', b'budgets', b'homes', b'storage_tasks')):
        raise RuntimeError('Policy backup catalog is incomplete')
    (bundle/'private/policy-before.catalog').write_bytes(listing)
    save(bundle, 'backup-verified.json', {'format':'custom', 'bytes':dump.stat().st_size,
                                        'catalog_verified':True, 'before_migration':True})


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('unexpected redirect from internal Policy')


def quantity_bytes(value):
    match = re.fullmatch(r'(\d+)(Ki|Mi|Gi|Ti|K|M|G|T)?', str(value))
    if not match:
        return None
    suffix = match[2] or ''
    multiplier = {'':1,'Ki':1<<10,'Mi':1<<20,'Gi':1<<30,'Ti':1<<40,
                  'K':10**3,'M':10**6,'G':10**9,'T':10**12}[suffix]
    return int(match[1])*multiplier


def runtime_evidence(bundle, owners):
    secret = kube('-n', 'lab-policy', 'get', 'secret', 'lab-policy-tokens')
    token = base64.b64decode(secret['data']['runtime']).decode()
    service = kube('-n', 'lab-policy', 'get', 'service', 'lab-policy-internal')
    origin = 'http://' + service['spec']['clusterIP'] + ':8100'
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        request = urllib.request.Request(origin+'/internal/v1/runtime/desired-state',
                                         headers={'Authorization':'Bearer '+token})
        with opener.open(request, timeout=5) as response:
            state = json.load(response)
        users = {u['user_id']:u for u in state['users'] if u['user_id'] in owners}
        if len(users)==2 and all(u.get('namespace_ready') for u in users.values()):
            evidence=[]
            for uid, u in users.items():
                ns = kube('get', 'namespace', u['namespace'])
                if ns['metadata']['labels'].get('lab.example/owner-id') != uid:
                    raise ValueError('runtime namespace owner mismatch')
                quotas = kube('-n', u['namespace'], 'get', 'resourcequotas')['items']
                target = u['quota']['home_storage_bytes']
                if target <= 0 or not any(q['spec']['hard'].get('persistentvolumeclaims')=='1' and
                           quantity_bytes(q['spec']['hard'].get('requests.storage')) == target for q in quotas):
                    raise ValueError('Home storage quota is missing')
                evidence.append({'owner':uid, 'namespace':u['namespace'], 'namespace_ready':True,
                                 'home_ready':u['home']['ready'],
                                 'desired_home_storage_bytes':u['quota']['home_storage_bytes'],
                                 'quotas':[q['spec']['hard'] for q in quotas]})
            save(bundle, 'runtime-ready.json', {'users':evidence})
            return
        time.sleep(3)
    raise RuntimeError('Runtime has not reported both namespaces ready; storage remains disabled')


def apply_control(bundle, plan):
    imported = load(bundle, 'evidence/imported.json')
    if {r['image'] for r in imported['images'] if r['imported']} != {r['image'] for r in plan['images']}:
        raise ValueError('new images have not been imported')
    backup_policy(bundle)
    run(['kubectl','-n','lab-policy','patch','deployment','lab-policy','--type=strategic',
         '--patch-file',bundle/'manifests/policy-patch.json'])
    run(['kubectl','-n','lab-policy','rollout','status','deployment/lab-policy','--timeout=90s'])
    run(['kubectl','apply','-f',bundle/'manifests/runtime.yaml'])
    run(['kubectl','-n','lab-runtime-system','rollout','status','deployment/lab-runtime','--timeout=100s'])
    runtime_evidence(bundle, plan['pilot_owners'])
    # Portal assets exceed the client-side last-applied annotation size limit.
    run(['kubectl','apply','--server-side','--field-manager=lab-portal-static',
         '-f',bundle/'manifests/portal-static.yaml'])
    run(['kubectl','-n','lab-portal-candidate','patch','deployment','lab-portal-candidate',
         '--type=strategic','--patch-file',bundle/'manifests/portal-patch.json'])
    run(['kubectl','-n','lab-portal-candidate','rollout','status',
         'deployment/lab-portal-candidate','--timeout=60s'])
    save(bundle, 'executed.json', {'executed':True,'stage':plan['stage'],
                                 'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
                                 'storage_installed':False,'admission_enabled':False})
    print(json.dumps({'control_plane_updated':True,'namespaces_ready':2,'home_provisioned':False}))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--action', choices=('check','import','apply'), default='check')
    parser.add_argument('--execute', action='store_true')
    args=parser.parse_args()
    os.umask(0o077)
    bundle=args.bundle.resolve()
    if args.action=='import':
        # The root terminal need not inherit a user's kubeconfig.
        plan=load(bundle,'PLAN.json')
        if {r['name'] for r in plan['images']} != {'lab-policy','lab-runtime'}:
            raise ValueError('unexpected image set')
        for row in plan['images']: image_check(bundle,row)
    else:
        plan=preflight(bundle)
    if not args.execute or args.action=='check':
        print(json.dumps({'preflight':True,'action':args.action,'executed':False,
                          'images':2,'runtime_objects':13,'storage_deferred':True}))
    elif args.action=='import': import_images(bundle,plan)
    else: apply_control(bundle,plan)


if __name__=='__main__':
    try:
        main()
    except (ValueError, RuntimeError, OSError, KeyError) as error:
        raise SystemExit(str(error)) from None

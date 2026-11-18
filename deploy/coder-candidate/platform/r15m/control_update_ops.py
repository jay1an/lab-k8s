#!/usr/bin/env python3
"""Update the two existing CPU control services; default is a read-only check."""
import argparse
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if not (HERE / 'control_ops.py').exists():
    sys.path.insert(0, str(HERE.parent / 'r14'))
import control_ops as ops

OWNERS = {'ef9e04e7-5ecd-4248-8d0f-00eaf4a11286',
          '913005cc-de2e-4ecc-a987-8dd770bcaf98'}
TARGETS = {'lab-policy': 'lab-policy', 'lab-runtime': 'lab-runtime-system'}
def support(plan):
    path = Path(plan['repository']) / 'deploy/coder-candidate/platform/cpu-pilot/trial_support.py'
    spec = importlib.util.spec_from_file_location('r15m_trial_support', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ops.ENV['KUBECONFIG'] = plan['operator_kubeconfig']
    return module


def deployment_shape(obj, name):
    spec = copy.deepcopy(obj['spec'])
    target = next(c for c in spec['template']['spec']['containers'] if c['name'] == name)
    target['image'] = '<reviewed-image>'
    if name == 'lab-policy':
        # Bootstrap is one-time configuration. Its existing administrator row
        # remains in PostgreSQL; retaining it renamed the subject at restart.
        target['env'] = [e for e in target.get('env', [])
                         if e['name'] != 'LAB_POLICY_BOOTSTRAP_ADMIN']
    return spec


def preservation(plan):
    db = json.loads(support(plan).sql("""
      SELECT jsonb_build_object(
        'subjects', (SELECT coalesce(jsonb_agg(to_jsonb(x)-'updated_at' ORDER BY coder_user_id),'[]') FROM subjects x),
        'budgets', (SELECT coalesce(jsonb_agg(to_jsonb(x)-'updated_at' ORDER BY coder_user_id),'[]') FROM budgets x),
        'homes', (SELECT coalesce(jsonb_agg(to_jsonb(x)-'updated_at' ORDER BY coder_user_id),'[]') FROM homes x),
        'admins', (SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY coder_user_id),'[]') FROM platform_admins x),
        'pools', (SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY id),'[]') FROM resource_pools x)
      )::text;
    """))
    volumes = []
    for kind in ('pv', 'pvc'):
        args = ['get', kind]
        if kind == 'pvc':
            args.append('-A')
        for obj in ops.kube(*args)['items']:
            volumes.append({'kind': kind, 'namespace': obj['metadata'].get('namespace', ''),
                            'name': obj['metadata']['name'], 'uid': obj['metadata']['uid'],
                            'spec': obj['spec'], 'phase': obj.get('status', {}).get('phase')})
    volumes.sort(key=lambda v: (v['kind'], v['namespace'], v['name']))
    return {'database': db, 'volumes': volumes}


def reservation_snapshot(plan):
    return json.loads(support(plan).sql("""
      SELECT jsonb_build_object(
        'reservations', (SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY id),'[]') FROM reservations x),
        'ledger', (SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY coder_user_id),'[]') FROM ledger x),
        'migrations', (SELECT jsonb_agg(version ORDER BY version) FROM schema_migrations)
      )::text;
    """))


def preflight(bundle, plan):
    if plan['stage'] != 'cpu-policy-runtime-release-fix' or set(plan['owners']) != OWNERS:
        raise ValueError('unexpected update scope')
    if plan.get('gpu_increment_included') or plan.get('gateway_changed') or plan.get('home_changed'):
        raise ValueError('the CPU update may not change GPU, Home or gateway configuration')
    if len(plan['images']) != 2 or {x['name'] for x in plan['images']} != set(TARGETS):
        raise ValueError('only the two reviewed control images are permitted')
    ops.ENV['KUBECONFIG'] = plan['operator_kubeconfig']
    baseline = ops.load(bundle, 'private/baseline.json')
    for image in plan['images']:
        ops.image_check(bundle, image)
        name, namespace = image['name'], TARGETS[image['name']]
        current = ops.kube('-n', namespace, 'get', 'deployment', name)
        before = baseline['deployments'][name]
        container = next(c for c in current['spec']['template']['spec']['containers'] if c['name'] == name)
        if current['metadata']['uid'] != before['metadata']['uid']:
            raise ValueError('a target deployment was replaced; review the new object')
        previous = next(c for c in before['spec']['template']['spec']['containers'] if c['name'] == name)
        if name == 'lab-policy':
            original_bootstrap = [e for e in previous.get('env', []) if e['name'] == 'LAB_POLICY_BOOTSTRAP_ADMIN']
            current_bootstrap = [e for e in container.get('env', []) if e['name'] == 'LAB_POLICY_BOOTSTRAP_ADMIN']
            if current_bootstrap and current_bootstrap != original_bootstrap:
                raise ValueError('bootstrap administrator changed outside this update')
        if container['image'] not in (previous['image'], image['image']):
            raise ValueError('a target image changed outside this plan')
        if deployment_shape(current, name) != deployment_shape(before, name):
            raise ValueError('deployment settings changed outside this image update')
        pod_spec = current['spec']['template']['spec']
        if current['spec']['replicas'] != 1 or pod_spec.get('nodeSelector', {}).get('kubernetes.io/hostname') != 'lab-control-01':
            raise ValueError('target service is no longer restricted to the import node')
        if name == 'lab-runtime':
            owner_arg = next(a for a in container['args'] if a.startswith('--pilot-owners='))
            if set(owner_arg.split('=', 1)[1].split(',')) != OWNERS:
                raise ValueError('Runtime owner scope changed')
    for owner in OWNERS:
        items = ops.kube('-n', 'coder-u-' + owner, 'get',
                         'pods,deployments,replicasets,statefulsets,daemonsets,jobs,cronjobs')['items']
        if items:
            raise ValueError('pilot workloads exist; inspect them before updating')
    current = preservation(plan)
    if current != baseline['preservation']:
        raise ValueError('preserved data or volume metadata changed; review before continuing')
    if any(p['open'] for p in current['database']['pools'] if p['id'] in ('cpu', 'gpu-standard', 'gpu-premium')):
        raise ValueError('pilot resource pools must remain paused for this update')
    return baseline


def activate(bundle, plan):
    imported = ops.load(bundle, 'evidence/imported.json')
    wanted = {x['image'] for x in plan['images']}
    if {x['image'] for x in imported['images'] if x['imported']} != wanted:
        raise ValueError('both new images must be imported before activation')
    ops.backup_policy(bundle)
    for name in ('lab-policy', 'lab-runtime'):
        image = next(x['image'] for x in plan['images'] if x['name'] == name)
        patch = bundle / (name + '-patch.json')
        container_patch = {'name': name, 'image': image}
        if name == 'lab-policy':
            container_patch['env'] = [{'name': 'LAB_POLICY_BOOTSTRAP_ADMIN', '$patch': 'delete'}]
        patch.write_text(json.dumps({'spec': {'template': {'spec': {'containers': [container_patch]}}}}))
        ops.run(['kubectl', '-n', TARGETS[name], 'patch', 'deployment', name,
                 '--type=strategic', '--patch-file', patch])
        ops.run(['kubectl', '-n', TARGETS[name], 'rollout', 'status',
                 'deployment/' + name, '--timeout=100s'])
    ops.runtime_evidence(bundle, plan['owners'])
    baseline = ops.load(bundle, 'private/baseline.json')
    if preservation(plan) != baseline['preservation']:
        raise ValueError('post-update preservation comparison failed; inspect evidence')
    ops.save(bundle, 'control-updated.json', {'source_ref': plan['source_ref'],
             'images': list(sorted(wanted)), 'data_preserved': True,
             'home_changed': False, 'gateway_changed': False, 'cpu_pool_opened': False})
    deadline = time.monotonic() + 110
    ids = set(plan['pending_reservations'])
    while True:
        state = reservation_snapshot(plan)
        selected = {r['id']: r for r in state['reservations'] if r['id'] in ids}
        released = (len(selected) == len(ids) and
                    all(r['state'] == 'RELEASED' and r['release_reason'] == 'never_created'
                        for r in selected.values()))
        ops.save(bundle, 'release-observation.json', state)
        if released:
            ops.save(bundle, 'activated.json', {'control_services_updated': True,
                     'released_never_created': len(ids), 'normal_evidence_path': True,
                     'data_preserved': True, 'cpu_pool_opened': False})
            print(json.dumps({'control_services_updated': True, 'released_never_created': len(ids),
                              'home_changed': False, 'gateway_changed': False}))
            return
        if time.monotonic() >= deadline:
            raise RuntimeError('control services updated; automatic release still requires inspection')
        time.sleep(3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--phase', choices=('import', 'activate'), default='import')
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    bundle = args.bundle.resolve()
    plan = ops.load(bundle, 'PLAN.json')
    if args.phase == 'activate' and os.geteuid() == 0:
        raise ValueError('activation must use the ordinary operator account')
    preflight(bundle, plan)
    if not args.execute:
        print(json.dumps({'preflight': True, 'executed': False, 'images': 2,
                          'phase': args.phase, 'gateway_changed': False, 'home_changed': False}))
    elif args.phase == 'import':
        ops.import_images(bundle, plan)
    else:
        activate(bundle, plan)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        message = str(error) if isinstance(error, (ValueError, RuntimeError)) else type(error).__name__
        print('CPU control update stopped: ' + message)
        raise SystemExit(1) from None

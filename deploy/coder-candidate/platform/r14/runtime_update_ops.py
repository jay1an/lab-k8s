#!/usr/bin/env python3
"""Update only the existing pilot Runtime image; default is read-only preflight."""
import argparse
import json
import os
from pathlib import Path

import control_ops as ops

OWNERS = {'ef9e04e7-5ecd-4248-8d0f-00eaf4a11286', '913005cc-de2e-4ecc-a987-8dd770bcaf98'}


def preflight(bundle, plan):
    if plan['stage'] != 'runtime-only-cpu-fix' or set(plan['owners']) != OWNERS:
        raise ValueError('unexpected operation scope')
    if len(plan['images']) != 1 or plan['images'][0]['name'] != 'lab-runtime':
        raise ValueError('only one Runtime image is permitted')
    ops.image_check(bundle, plan['images'][0])
    ops.ENV['KUBECONFIG'] = plan['operator_kubeconfig']
    d = ops.kube('-n', 'lab-runtime-system', 'get', 'deployment', 'lab-runtime')
    spec = d['spec']['template']['spec']
    c = next(c for c in spec['containers'] if c['name'] == 'lab-runtime')
    if c['image'] not in (plan['previous_image'], plan['images'][0]['image']):
        raise ValueError('live Runtime changed outside this update')
    allowed = next((a.split('=', 1)[1] for a in c['args'] if a.startswith('--pilot-owners=')), '')
    if set(allowed.split(',')) != OWNERS or d['spec']['replicas'] != 1:
        raise ValueError('pilot owner or replica restriction changed')
    if spec.get('nodeSelector', {}).get('kubernetes.io/hostname') != 'lab-control-01':
        raise ValueError('Runtime is no longer pinned to the reviewed import node')
    return c


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle', required=True, type=Path)
    p.add_argument('--phase', choices=['import', 'activate'], default='import')
    p.add_argument('--execute', action='store_true')
    a = p.parse_args()
    os.umask(0o077)
    b = a.bundle.resolve()
    plan = ops.load(b, 'PLAN.json')
    before = preflight(b, plan)
    if not a.execute:
        print(json.dumps({'preflight': True, 'executed': False, 'phase': a.phase,
                          'images': 1, 'home_changed': False, 'gateway_changed': False}))
        return
    if a.phase == 'import':
        ops.import_images(b, plan)
        return
    imported = ops.load(b, 'evidence/imported.json')
    wanted = plan['images'][0]['image']
    if [x['image'] for x in imported['images'] if x['imported']] != [wanted]:
        raise ValueError('the replacement image import has not been confirmed')
    # Change exactly the existing container image; all credentials, volumes,
    # owner selectors, budgets and other application deployments stay intact.
    patch = {'spec': {'template': {'spec': {'containers': [
        {'name': 'lab-runtime', 'image': wanted}]}}}}
    patch_file = b/'runtime-patch.json'
    patch_file.write_text(json.dumps(patch))
    ops.run(['kubectl', '-n', 'lab-runtime-system', 'patch', 'deployment', 'lab-runtime',
             '--type=strategic', '--patch-file', patch_file])
    try:
        ops.run(['kubectl', '-n', 'lab-runtime-system', 'rollout', 'status',
                 'deployment/lab-runtime', '--timeout=90s'])
        ops.runtime_evidence(b, plan['owners'])
    except Exception:
        ops.save(b, 'activation-failed.json', {'requested_image': wanted,
                 'previous_image': before['image'], 'home_or_data_deleted': False})
        raise
    ops.save(b, 'activated.json', {'image': wanted, 'source_ref': plan['source_ref'],
             'namespaces_ready': 2, 'home_changed': False, 'gateway_changed': False,
             'admission_or_template_enabled': False})
    print(json.dumps({'runtime_updated': True, 'namespaces_ready': 2, 'home_changed': False}))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('Runtime update stopped: '+str(error) if isinstance(error, (ValueError, RuntimeError))
              else 'Runtime update stopped: '+type(error).__name__)
        raise SystemExit(1) from None

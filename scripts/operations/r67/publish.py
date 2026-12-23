"""Use the native Keycloak administration API to update presentation only."""
import os
from pathlib import Path
import runpy
import subprocess as sp
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from appearance import BRAND, RECOVERY, apply, check_fields, current, ensure, fresh, matches, undo

ROOT = Path(__file__).resolve().parents[3]
ADMIN = runpy.run_path(str(ROOT / 'scripts/operations/nextcloud-idp-stage.py'))
REALM = '/admin/realms/lab-candidate'
IMAGE = 'localhost/lab-keycloak@sha256:111d57b9d6704a9e70678213ca1d39da99ff3e5f1d856eb3fe982e91171d2f0c'


def deployment():
    obj = ADMIN['resource']('deploy', 'keycloak')
    pod = obj['spec']['template']['spec']
    ensure(obj['status']['availableReplicas'] == obj['spec']['replicas'] == 1 and
           obj['metadata']['generation'] == obj['status']['observedGeneration'] and
           pod['nodeSelector']['kubernetes.io/hostname'] == 'lab-control-02' and
           len(pod['containers']) == 1 and pod['containers'][0]['image'] == IMAGE, 'deployment changed')
    return obj['metadata']['uid'], obj['metadata']['generation']


def connect():
    call = ADMIN['admin_api']()
    info = call('GET', '/admin/serverinfo')
    ensure(info['systemInfo']['version'] == '26.8.2' and
           BRAND['loginTheme'] in [item['name'] for item in info['themes']['login']], 'theme unavailable')
    return call


def verify(before, old):
    live = current(connect(), REALM)
    check_fields(before[0], live[0])
    ensure(matches(live, BRAND, RECOVERY), 'unexpected theme or message')
    sp.run(['node', ROOT / 'scripts/review/r67/view.cjs', '--live', BRAND['loginTheme']],
           cwd=ROOT, timeout=100, check=True)
    sp.run(['node', ROOT / 'scripts/review/r66/student.cjs', 'exchange'], cwd=ROOT, timeout=120, check=True)
    ensure(deployment() == old, 'deployment changed')
    print('PASS live login, Cloud, unchanged Keycloak deployment')


def main():
    os.umask(0o077)
    (ROOT / 'target/r67').mkdir(exist_ok=True)
    ensure(len(sys.argv) == 2 and sys.argv[1] in ('--check', '--apply', '--verify', '--restore', '--remove-mail-note'),
           'select operation')
    mode = sys.argv[1]
    ensure(sp.check_output(['kubectl', 'config', 'current-context']).strip() == b'kubernetes-admin@lab-gpu-cloud'
           and ADMIN['REALM'] == REALM, 'unexpected context')
    old = deployment()
    call = connect()
    baseline = current(call, REALM)
    ensure(baseline[0]['realm'] == 'lab-candidate' and baseline[0]['enabled'], 'wrong realm')
    if mode in ('--restore', '--remove-mail-note'):
        ensure(matches(baseline, BRAND, RECOVERY) or matches(baseline, BRAND, {}), 'local edits present')
        undo(call, REALM, mail_only=mode == '--remove-mail-note')
        print('PASS removed managed keys')
        return
    if mode == '--verify' or matches(baseline, BRAND, RECOVERY):
        if mode == '--check':
            print('PASS expected branding present')
            return
        verify(baseline, old)
        return
    fresh(baseline)
    print('PASS native theme available, no SMTP and no local branding or language overrides')
    if mode == '--check':
        return
    changed = False

    def track(method, path, body=None):
        nonlocal changed
        result = call(method, path, body)
        if method != 'GET':
            changed = True
        return result

    try:
        apply(track, REALM, baseline)
        verify(baseline, old)
    except BaseException:
        if changed:
            undo(connect(), REALM)
            print('Restored earlier theme and removed only R67 overrides')
        raise


if __name__ == '__main__':
    main()

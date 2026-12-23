"""Test a new student's Home end to end using isolated identities and database.

By default this does not contact a cluster. --trial also creates an empty
temporary Longhorn volume and runs the non-root initializer on the T4 nodes.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from local.isolated import ROOT, environment, postgres
from local.scratch import temporary


def require(condition, why):
    if not condition:
        raise RuntimeError(why)


def run_test(service, package, folder, env, *, build=False, race=False):
    module = ROOT / 'services' / ('lab-' + service)
    overlay = folder / 'overlay.json'
    source = HERE / 'interop' / service / 'onboarding_test.go'
    overlay.write_text(json.dumps({'Replace': {str(module / package / 'student_interop_test.go'): str(source)}}))
    args = ['-c', '-o', folder / 'runtime.test'] if build else ['-count=1', '-run', '^TestStudentContract$']
    flags = ['-race'] if race else []
    subprocess.run(['go', 'test', '-overlay', overlay, *flags, *args, './' + package],
                   cwd=module, env={**env, 'LAB_STUDENT_TRIAL_DIR': str(folder)}, timeout=120, check=True)


def project(folder, uid=''):
    env = {**environment(), 'LAB_STUDENT_TRIAL_DIR': str(folder), 'LAB_STUDENT_TRIAL_PVC_UID': uid}
    subprocess.run([folder / 'runtime.test', '-test.run=^TestStudentContract$'],
                   cwd=folder, env=env, timeout=45, check=True)
    return [json.loads((folder / key).read_text()) for key in ('home.json', 'init.json')]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trial', action='store_true')
    parser.add_argument('--race', action='store_true')
    options = parser.parse_args()
    os.umask(0o077)
    with temporary('r71-projection-') as private:
        folder = Path(private)
        # Go's internal packages stay inside their own modules. The controller
        # process talks to the Policy test server only over its loopback URL.
        run_test('runtime', 'internal/controller', folder, dict(environment(), TMPDIR=private), build=True, race=options.race)
        with postgres() as env:
            run_test('policy', 'internal/httpapi', folder, dict(env, TMPDIR=private), race=options.race)
        home, _ = project(folder)
        print('PASS isolated enrollment, repeat, storage task and Runtime projection for 20 GiB Home')
        print('PASS first CPU build and restart, controller restart, usage and confirmed release')
        if options.trial:
            from trial_disk import rehearse
            rehearse(home, lambda uid: project(folder, uid)[1])


if __name__ == '__main__':
    main()

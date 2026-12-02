#!/usr/bin/env python3
"""R34J: isolated admin CLI + actual Policy HTTP/Runtime READY protocol."""
import importlib.util
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
GO = Path('/home/jay1an/coder/tools/go/bin/go')
OWNER = '913005cc-de2e-4ecc-a987-8dd770bcaf98'


def main():
    os.umask(0o077)
    out = ROOT / 'target/review-r34j'
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    (out / 'review.json').unlink(missing_ok=True)
    spec = importlib.util.spec_from_file_location('r34j_pg', ROOT / 'scripts/review/r25-regressions/run-policy.py')
    pg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pg)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('LAB_POLICY_', 'W5_'))}
    env.update(GOTOOLCHAIN='local', GOPROXY='off', PATH=str(GO.parent) + ':' + env.get('PATH', ''))
    source = ROOT / 'services/lab-policy'
    for command in ['lab-policy', 'lab-policy-home-migrate']:
        subprocess.run([str(GO), 'build', '-o', str(out / command), './cmd/' + command],
                       cwd=source, env=env, check=True, capture_output=True, timeout=90)
    checks = []

    def check(name, passed):
        checks.append({'name': name, 'passed': bool(passed)})
        print(json.dumps(checks[-1]), flush=True)
        if not passed:
            raise RuntimeError(name)

    with pg.isolated_postgres(out) as (base, pg_env), tempfile.TemporaryDirectory(dir=out) as temporary:
        env['TMPDIR'] = temporary
        db = 'r34j_' + uuid.uuid4().hex[:12]

        def sql(statement, database=db):
            return subprocess.run([str(pg.PG), base + database + '?sslmode=disable', '-v', 'ON_ERROR_STOP=1', '-tAc', statement],
                                  env=pg_env, check=True, capture_output=True, text=True, timeout=10).stdout.strip()

        sql('CREATE DATABASE ' + db, 'postgres')
        proc = None
        try:
            dsn = base + db + '?sslmode=disable'
            test_env = {**env, 'LAB_POLICY_TEST_DSN': dsn}
            tests = subprocess.run([str(GO), 'test', '-json', './internal/store', './cmd/lab-policy-home-migrate',
                                    '-run', '^TestR34J', '-count=1', '-timeout=45s'],
                                   cwd=source, env=test_env, capture_output=True, text=True, timeout=80)
            (out / 'admin-tests.log').write_text(tests.stdout + tests.stderr)
            events = [json.loads(x) for x in tests.stdout.splitlines() if x.startswith('{')]
            terminal = [e for e in events if e.get('Test') and e.get('Action') in ('pass', 'fail', 'skip')]
            check('worker-admin-tests-with-real-PG-no-skip', tests.returncode == 0 and len(terminal) >= 2 and
                  all(e['Action'] == 'pass' for e in terminal))

            # Hold distinct ephemeral sockets until all port numbers are selected.
            sockets = [socket.socket(), socket.socket()]
            try:
                for s in sockets:
                    s.bind(('127.0.0.1', 0))
                public, internal = [s.getsockname()[1] for s in sockets]
            finally:
                for s in sockets:
                    s.close()
            runtime_token, storage_token = secrets.token_hex(24), secrets.token_hex(24)
            api = f'http://127.0.0.1:{internal}'
            launch_env = {**env, 'LAB_POLICY_DATABASE_URL': dsn, 'LAB_POLICY_CODER_URL': 'http://127.0.0.1:9',
                          'LAB_POLICY_CODER_TOKEN': secrets.token_hex(24), 'LAB_POLICY_CSRF_KEY': secrets.token_hex(32),
                          'LAB_POLICY_PUBLIC_LISTEN': f'127.0.0.1:{public}',
                          'LAB_POLICY_INTERNAL_LISTEN': f'127.0.0.1:{internal}',
                          'LAB_POLICY_RUNTIME_TOKEN': runtime_token, 'LAB_POLICY_STORAGE_TOKEN': storage_token,
                          'LAB_POLICY_BOOTSTRAP_ADMIN': OWNER}
            with (out / 'policy.log').open('w') as log:
                proc = subprocess.Popen([str(out / 'lab-policy')], env=launch_env, stdout=log, stderr=subprocess.STDOUT)
            for _ in range(100):
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{public}/healthz', timeout=1) as response:
                        if response.status == 200:
                            break
                except (OSError, urllib.error.URLError):
                    if proc.poll() is not None:
                        raise RuntimeError('private Policy exited; see private log')
                    time.sleep(.05)
            else:
                raise RuntimeError('private Policy did not start')

            claim = 'home-' + OWNER.replace('-', '')
            volume = 'lab-home-' + OWNER.replace('-', '') + '-r34'
            # Only the pre-existing legacy source is synthetic fixture SQL.
            # Identity, target initialization and target READY must use normal APIs.
            sql(f"UPDATE subjects SET username='r8-admin',is_admin=false WHERE coder_user_id='{OWNER}'; "
                f"UPDATE homes SET status='READY',backend_kind='',uid=10000,gid=10000,project_id=100000,"
                f"hard_limit_bytes={100 << 30},claim='{claim}',volume_name='legacy-nfs-pv',"
                f"initialized=false,enforce='project_quota' WHERE coder_user_id='{OWNER}'; "
                f"UPDATE budgets SET home_bytes={100 << 30} WHERE coder_user_id='{OWNER}'")
            request = urllib.request.Request(api + '/internal/v1/storage/home/identities',
                      data=json.dumps({'owner_id': OWNER, 'uid': 10000, 'gid': 10000, 'linux_username': 'r8-admin'}).encode(),
                      headers={'Authorization': 'Bearer ' + storage_token, 'Content-Type': 'application/json'})
            with urllib.request.urlopen(request, timeout=5) as response:
                check('normal-storage-identity-10000-registration', response.status == 201)
            target = out / 'target.json'
            target.write_text(json.dumps({'claim': claim, 'volume': volume, 'storage_class': 'lab-home-longhorn',
                                         'csi_driver': 'driver.longhorn.io', 'desired_bytes': 100 << 30}))

            def cli(command):
                args = [str(out / 'lab-policy-home-migrate'), command, '--owner', OWNER]
                if command in ('begin', 'switch'):
                    args += ['--target', str(target)]
                return subprocess.run(args, env={**env, 'LAB_POLICY_DATABASE_URL': dsn},
                                      capture_output=True, text=True, timeout=10)

            plan = cli('plan')
            check('platform-admin-true-with-legacy-flag-false', plan.returncode == 0 and json.loads(plan.stdout)['is_admin'])

            def fingerprint():
                return sql("SELECT json_build_array((SELECT json_agg(h) FROM homes h),"
                           "(SELECT json_agg(m) FROM home_migrations m),"
                           "(SELECT json_agg(t) FROM storage_tasks t),"
                           "(SELECT count(*) FROM audit_events))::text")

            def deny(command):
                before = fingerprint()
                result = cli(command)
                check('nonadmin-' + command + '-denied-without-side-effects', result.returncode != 0 and
                      'not a Lab administrator' in result.stderr and before == fingerprint())

            def set_admin(enabled):
                if enabled:
                    sql(f"UPDATE subjects SET is_admin=false WHERE coder_user_id='{OWNER}'; "
                        f"INSERT INTO platform_admins(coder_user_id,source) VALUES ('{OWNER}','bootstrap') ON CONFLICT DO NOTHING")
                else:
                    sql(f"UPDATE subjects SET is_admin=true WHERE coder_user_id='{OWNER}'; DELETE FROM platform_admins WHERE coder_user_id='{OWNER}'")

            set_admin(False)
            plan = cli('plan')
            check('legacy-admin-true-does-not-grant-platform-admin', plan.returncode == 0 and not json.loads(plan.stdout)['is_admin'])
            deny('begin')
            set_admin(True)
            result = cli('begin')
            check('validated-admin-begin-enters-COPYING', result.returncode == 0 and json.loads(result.stdout)['state'] == 'COPYING')
            set_admin(False)
            deny('switch')
            deny('abort')
            set_admin(True)
            result = cli('switch')
            check('validated-admin-switch-creates-provision-task', result.returncode == 0 and
                  sql(f"SELECT status FROM homes WHERE coder_user_id='{OWNER}'") == 'PROVISIONING')
            task_id = sql(f"SELECT provision_task_id FROM homes WHERE coder_user_id='{OWNER}'")
            runtime = ROOT / 'services/lab-runtime'
            overlay = out / 'runtime-overlay.json'
            overlay.write_text(json.dumps({'Replace': {str(runtime / 'internal/controller/coordinator_r34j_test.go'):
                                                      str(ROOT / 'scripts/review/w5-r34j-runtime_test.go')}}))
            result = subprocess.run([str(GO), 'test', '-json', '-overlay=' + str(overlay), './internal/controller',
                                     '-run', '^TestW5R34JMigrationTaskInitAndReady$', '-count=1', '-timeout=40s'],
                                    cwd=runtime, env={**env, 'W5_POLICY_URL': api, 'W5_RUNTIME_TOKEN': runtime_token,
                                    'W5_STORAGE_TOKEN': storage_token, 'W5_OWNER': OWNER, 'W5_TASK_ID': task_id},
                                    capture_output=True, text=True, timeout=70)
            (out / 'runtime-ready.log').write_text(result.stdout + result.stderr)
            terminal = [json.loads(x) for x in result.stdout.splitlines() if x.startswith('{')]
            check('actual-Policy-HTTP-to-Runtime-init-and-READY', result.returncode == 0 and any(
                  e.get('Test') == 'TestW5R34JMigrationTaskInitAndReady' and e.get('Action') == 'pass' for e in terminal))
            check('target-READY-initialized-100GiB-10000-with-admin-audit',
                  sql(f"SELECT status || ':' || initialized || ':' || uid || ':' || gid || ':' || hard_limit_bytes "
                      f"FROM homes WHERE coder_user_id='{OWNER}'") == 'READY:true:10000:10000:107374182400' and
                  sql(f"SELECT count(*) FROM audit_events WHERE actor_id='{OWNER}' AND action IN ('home.migration.begin','home.migration.switch')") == '2')
        finally:
            if proc is not None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=8)
            sql('DROP DATABASE ' + db + ' WITH (FORCE)', 'postgres')
    report = {'passed': len(checks), 'failed': 0, 'synthetic_only': True, 'physical_CSI_verified': False,
              'actual_Policy_HTTP': True, 'actual_Runtime_controller': True, 'checks': checks}
    (out / 'review.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'passed': len(checks), 'failed': 0}), flush=True)


if __name__ == '__main__':
    main()

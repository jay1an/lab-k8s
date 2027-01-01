"""Current development checks. No kubeconfig, sudo, live login or deployments.

Use --only to select components or --full for the entire isolated suite. --browser covers workspace setup with local
fixtures and enrollment against the private HTTP stack. --race adds Go's race detector. --nextcloud
checks personal mounts and the paper archive in a disposable copy of Nextcloud.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / 'operations')]
from local.isolated import ROOT, review_environment, postgres
from local.cloud_instance import CLOUD, PAPERS, php_path
from local.execution import Cancelled, cancellation, check_parent, run_step
from local.scratch import temporary
from local.prerequisites import python_packages
from local.toolchain import Plan

PYTHON = [sys.executable, '-IBu']
WEB = ROOT / 'web/lab-portal'
GROUPS = ('docs', 'ops', 'student', 'portal', 'http', 'policy', 'runtime', 'resources', 'storage', 'exchange', 'cloud')
ALL_GROUPS = (*GROUPS, 'accounts', 'paper-roles')


class Checks:
    def __init__(self, options, env):
        self.options = options
        self.env = env
        target = ROOT / 'target'
        target.mkdir(exist_ok=True)
        self.logs = Path(tempfile.mkdtemp(prefix='local-check-', dir=target))
        print('Logs', self.logs, flush=True)

    def run(self, name, command, *, cwd=ROOT, env=None, expect_empty=False):
        log = self.logs / (name + '.log')
        start = time.monotonic()
        print(f'  {name} …', end='', flush=True)
        with log.open('w') as stream:
            exit_code = run_step(command, cwd=cwd, env=env or self.env,
                                 stdout=stream, stderr=subprocess.STDOUT, parent_pid=self.options.parent_pid)
        body = log.read_text(errors='replace')
        if expect_empty and not exit_code and body.strip():
            exit_code = 1
        if exit_code:
            print(f' failed. See {log}')
            print('\n'.join(body.splitlines()[-20:]))
            raise SystemExit(exit_code)
        summary = re.search(r'Ran (\d+) tests|Tests\s+(\d+) passed', body)
        passed = ' ' + (summary[1] or summary[2]) + ' tests' if summary else ''
        print(f' PASS{passed} ({time.monotonic() - start:.1f}s)', flush=True)
        if name in ('http', 'enrollment', 'paper-flow', 'docs'):
            for line in body.splitlines():
                if line.startswith(('PASS ', 'Results ')):
                    print('   ', line)

    def unit(self, name, tests):
        # A missed test double must not inherit the operator's credentials.
        with tempfile.TemporaryDirectory(dir=self.env['TMPDIR']) as home:
            disabled = Path(home) / 'no-cluster'
            disabled.write_text('apiVersion: v1\nkind: Config\ncontexts: []\n')
            env = dict(self.env, HOME=home, KUBECONFIG=str(disabled))
            self.run(name, [*PYTHON, '-m', 'unittest', 'discover', '-s', tests, '-p', 'test_*.py'], env=env)

    def portal_browser(self):
        from local.browser_env import browser_environment
        from portal_build import BUILD_ENV

        # Creation is only visible with the production flags. Chromium serves
        # the bundle and synthetic API replies locally, with no network fallback.
        dist = Path(self.env['TMPDIR']) / 'portal-dist'
        self.run('portal-browser-build', ['node_modules/.bin/vite', 'build', '--outDir', dist],
                 cwd=WEB, env={**self.env, **BUILD_ENV})
        with browser_environment(self.env) as browser:
            self.run('portal-overview', ['node', HERE / 'local/browser/overview.cjs', dist, self.logs], env=browser)
            self.run('portal-image-upload', ['node', HERE / 'local/browser/image-upload.cjs', dist, self.logs], env=browser)
            self.run('portal-components', ['node', HERE / 'local/browser/components.cjs', dist, self.logs], env=browser)
            self.run('portal-task-history', ['node', HERE / 'local/browser/task-history.cjs', dist, self.logs], env=browser)
            self.run('portal-task-resume', ['node', HERE / 'local/browser/task-resume.cjs', dist, self.logs], env=browser)
            self.run('portal-task-actions', ['node', HERE / 'local/browser/task-actions.cjs', dist, self.logs], env=browser)
            self.run('portal-files', ['node', HERE / 'local/browser/training-files.cjs', dist, self.logs], env=browser)
            self.run('portal-logout', ['node', HERE / 'local/browser/logout.cjs', dist, self.logs], env=browser)
            self.run('portal-training', ['node', HERE / 'r83/training.cjs', dist, self.logs], env=browser)
            self.run('portal-members', ['node', HERE / 'r77/ui.cjs', dist, self.logs], env=browser)
            self.run('portal-templates', ['node', HERE / 'local/browser/resource-templates.cjs', dist, self.logs], env=browser)
            self.run('portal-gpu-overview', ['node', HERE / 'local/browser/gpu-overview.cjs', dist, self.logs], env=browser)
            self.run('portal-student-services', ['node', HERE / 'r79/ui.cjs', dist, self.logs], env=browser)
            for scenario in ('onboarding', 'workspace'):
                self.run('portal-' + scenario,
                         ['node', HERE / 'r71' / (scenario + '.cjs'), dist, self.logs], env=browser)

    def go(self, name, folder=None):
        if folder is None:
            folder = ROOT / 'services' / ('lab-' + name)
        # gofmt -l reports unformatted paths on stdout and still exits zero.
        self.run(name + '-gofmt', ['gofmt', '-l', '.'], cwd=folder, expect_empty=True)
        self.run(name + '-vet', ['go', 'vet', './...'], cwd=folder)
        race = ['-race'] if self.options.race else []
        command = ['go', 'test', *race, '-count=1', '-timeout=210s', './...']
        if name == 'policy':
            # LAB_POLICY_TEST_DSN is generated by the isolated server, never inherited.
            with postgres() as pg:
                self.run(name, command, cwd=folder, env={**pg, **self.env, 'PATH': pg['PATH']})
            extra = ['--race'] if self.options.race else []
            self.run('personal-images', [*PYTHON, HERE / 'r57/pipeline.py', *extra])
        else:
            self.run(name, command, cwd=folder)

    def check(self, group):
        if group == 'docs':
            self.run('docs', [*PYTHON, HERE / 'local/docs.py'])
        elif group == 'portal':
            self.run('portal-inputs', ['node', HERE / 'local/portal-inputs.mjs'])
            for script in ('check:contract', 'typecheck'):
                self.run(script.replace(':', '-'), ['npm', 'run', script], cwd=WEB)
            # Reuse the portal compiler without introducing an npm build step for Nextcloud.
            self.run('paper-js', [WEB / 'node_modules/.bin/tsc', '--skipLibCheck', '--checkJs',
                                  '--noEmit', '--noUnusedLocals', '--noUnusedParameters', '--target', 'es2022',
                                  '--module', 'esnext', PAPERS / 'tests/r46_ui/nextcloud.d.ts',
                                  *sorted((PAPERS / 'js/r46').glob('*.js'))])
            for script in ('r24-theme-check', 'r25-resource-theme-check', 'r26-regressions/standalone-theme-check'):
                self.run(Path(script).name, ['node', HERE / (script + '.cjs'), ROOT])
            # The two HTTP suites are run in the http group, with a new database.
            self.run('portal', ['npm', 'test', '--', '--maxWorkers=4', '--minWorkers=1',
                                '--exclude', 'src/tests/live-*.integration.test.ts'], cwd=WEB)
            if self.options.browser:
                self.portal_browser()
        elif group == 'http':
            browser = ['--browser'] if self.options.browser else []
            self.run('http', [*PYTHON, HERE / 'r5-cross-service.py', '--portal-tests', *browser])
        elif group in ('policy', 'runtime', 'resources'):
            self.go(group)
            if group == 'runtime':
                self.run('training-runner', [*PYTHON, HERE / 'r58/runner_test.py'])
                self.run('training-bundle', [*PYTHON, HERE / 'r58/bundle_test.py'])
                self.run('training-resume', [*PYTHON, HERE / 'r58/resume_test.py'])
        elif group == 'student':
            self.unit('environment', ROOT / 'deploy/workspace-images/student-env/tests')
            self.unit('workspace-status', ROOT / 'deploy/workspace-observability-r31')
            race = ['--race'] if self.options.race else []
            self.run('enrollment', [*PYTHON, HERE / 'r71/student_home.py', *race])
        elif group == 'storage':
            self.unit('storage', ROOT / 'services/lab-storage/tests')
            self.unit('experiment-volumes', ROOT / 'deploy/platform/exchange_longhorn/tests')
        elif group == 'exchange':
            folder = ROOT / 'deploy/coder-candidate/r50/cloud'
            self.go('exchange', folder)
            self.run('mount-binding', [*PYTHON, '-m', 'unittest', 'discover', '-s', folder / 'tests',
                                       '-p', 'test_mount_binding.py'])
        elif group == 'cloud':
            php = php_path()
            self.run('folders', [php, HERE / 'r71/folders.php'])
            self.unit('library', CLOUD / 'library')
            self.unit('papers', CLOUD / 'paper_archive/tests')
            self.run('paper-name', [php, PAPERS / 'tests/r46_identity/profile_name.php'])
            self.run('paper-routes', [php, HERE / 'r71/paper_routes.php', PAPERS])
            self.run('paper-ui', ['node', PAPERS / 'tests/r46_ui/ui.test.mjs'])
            self.run('paper-decisions', ['node', '--test', PAPERS / 'tests/r46_ui/decisions.test.mjs'])
            self.run('paper-uploads', ['node', '--test', PAPERS / 'tests/r46_ui/uploads.test.mjs'])
            self.run('paper-exports', ['node', '--test', PAPERS / 'tests/r46_ui/exports.test.mjs'])
            if self.options.nextcloud:
                screens = ['--screenshots', self.logs] if self.options.browser else []
                self.run('paper-flow', [*PYTHON, HERE / 'nextcloud.py', *screens])
        elif group == 'paper-roles':
            self.run('paper-roles', [*PYTHON, PAPERS / 'tests/r46_ui/real.py', '--screenshots', self.logs])
        elif group == 'accounts':
            # First login and the required password change use a real browser.
            self.run('maintenance', [*PYTHON, HERE / 'r79/maintenance.py'])
            self.run('accounts', [*PYTHON, HERE / 'r79/lifecycle.py'])
            cloud_login = ['--cloud'] if self.options.nextcloud else []
            self.run('member-login', [*PYTHON, HERE / 'r77/integration.py', *cloud_login])
        elif group == 'ops':
            self.unit('ops', HERE / 'r71')
            self.unit('gpu-measurements', HERE / 'live_gpu' / 'qwen')
            self.run('reader-renewal', [*PYTHON, ROOT / 'scripts/operations/test_coder_read_renew.py'])
            self.unit('personal-files', HERE / 'r76')
            self.unit('members', HERE / 'r77')
            self.unit('student-services', HERE / 'r79')
        else:
            raise ValueError(group)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    groups = parser.add_mutually_exclusive_group()
    groups.add_argument('--only', choices=ALL_GROUPS, nargs='+')
    groups.add_argument('--full', action='store_true', help='all groups including logins, roles, browser, race detector and Nextcloud')
    parser.add_argument('--preflight', action='store_true', help='check local prerequisites and Go caches without starting services')
    parser.add_argument('--race', action='store_true')
    parser.add_argument('--browser', action='store_true')
    parser.add_argument('--nextcloud', action='store_true')
    parser.add_argument('--committed', action='store_true', help='test HEAD in a clean folder with offline dependencies')
    parser.add_argument('--parent-pid', type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.full:
        args.only = ALL_GROUPS
        args.browser = args.race = args.nextcloud = True
    if args.nextcloud and args.only and not {'accounts', 'cloud'}.intersection(args.only):
        parser.error('--nextcloud requires the accounts or cloud group')
    if args.browser and args.only and not {'portal', 'http', 'accounts', 'paper-roles'}.intersection(args.only) and not args.nextcloud:
        parser.error('--browser requires portal, http, accounts, paper-roles or cloud with --nextcloud')
    os.umask(0o077)
    selected = tuple(dict.fromkeys(args.only or GROUPS))
    try:
        with cancellation():
            check_parent(args.parent_pid)
            verify(args, selected)
    except Cancelled as error:
        parser.exit(error.exit_code, '已中断本地检查。\n')
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'本地检查中止。{error}\n')


def verify(args, selected):
    if args.committed:
        from local import committed
        committed.run(args, selected)
        return
    python_packages(selected, args.nextcloud)
    with temporary('lab-check-') as work:
        env = review_environment(work)
        plan = Plan.select(selected, args)
        env.update(plan.paths(env))
        if os.environ.get('LAB_BROWSER_DEPS'):
            env['LAB_BROWSER_DEPS'] = str(Path(os.environ['LAB_BROWSER_DEPS']).resolve())
        plan.check(env, race=args.race, probe_cache=args.preflight)
        if args.preflight:
            print('PASS prerequisites for', ', '.join(selected) + '. No tests or services started.')
            return
        print('Temporary files under', Path(work).parent, flush=True)
        checks = Checks(args, env)
        if {'policy', 'runtime'}.intersection(selected):
            checks.go('training-hardware', ROOT / 'services/training-hardware')
        if {'runtime', 'resources'}.intersection(selected):
            checks.go('resource-accounting', ROOT / 'services/resource-accounting')
        if {'policy', 'runtime'}.issubset(selected):
            from local import expansion
            expansion.check(checks)
        for group in selected:
            checks.check(group)
    print('PASS selected local checks. No live resources used.')


if __name__ == '__main__':
    main()

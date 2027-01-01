"""Resolve the offline development tools used by the selected checks."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from .cloud_instance import PACKAGE, bundle, oidc_bundle, php_path, verified_bundle, verified_oidc
from .isolated import ROOT, postgres_bin
from .prerequisites import account_tools

WEB = 'web/lab-portal'
BROWSER = 'scripts/review/local/browser'
DAV = 'deploy/coder-candidate/r50/cloud'
MODULES = {
    'services/training-hardware': {'policy', 'runtime', 'http', 'student', 'accounts'},
    'services/resource-accounting': {'runtime', 'resources', 'http', 'student'},
    'services/lab-policy': {'policy', 'http', 'student', 'accounts'},
    'services/lab-resources': {'resources', 'http'},
    'services/lab-runtime': {'runtime', 'student'},
    DAV: {'exchange', 'dav-check'},
}


@dataclass(frozen=True)
class Plan:
    groups: frozenset[str]
    packages: tuple[str, ...]
    modules: tuple[str, ...]

    @classmethod
    def select(cls, groups, options):
        selected = set(groups)
        if options.nextcloud:
            selected.add('nextcloud')
            if 'cloud' in selected:
                selected.add('dav-check')
        packages = []
        if selected & {'portal', 'http'}:
            packages.append(WEB)
        if options.browser or selected & {'accounts', 'paper-roles'}:
            packages.append(BROWSER)
        modules = tuple(folder for folder, needed in MODULES.items() if needed & selected)
        return cls(frozenset(selected), tuple(packages), modules)

    def paths(self, env):
        """Keep discovered paths valid across git archive and a change of directory."""
        paths = {}
        if 'accounts' in self.groups:
            paths.update(account_tools())
            if 'nextcloud' in self.groups:
                paths['LAB_TEST_USER_OIDC'] = str(oidc_bundle())
        if self.groups & {'http', 'policy', 'student', 'accounts'}:
            pg = env.copy()
            paths['LAB_TEST_PG_BIN'] = str(postgres_bin(pg))
            if 'LD_LIBRARY_PATH' in pg:
                paths['LAB_TEST_PG_LIB'] = pg['LD_LIBRARY_PATH']
        if self.groups & {'cloud', 'nextcloud', 'paper-roles'}:
            paths['LAB_TEST_PHP'] = str(php_path())
        local_cloud = os.environ.get('LAB_TEST_NEXTCLOUD') or (ROOT / 'target/tools' / PACKAGE).is_file()
        if self.groups & {'paper-roles', 'nextcloud'} or (BROWSER in self.packages and local_cloud):
            paths['LAB_TEST_NEXTCLOUD'] = str(bundle())
        if BROWSER in self.packages and os.environ.get('LAB_TEST_CJK_FONT'):
            paths['LAB_TEST_CJK_FONT'] = str(Path(os.environ['LAB_TEST_CJK_FONT']).resolve(strict=True))
        return paths

    def check(self, env, *, race=False, probe_cache=False):
        """Check executable paths before a suite spends time building fixtures."""
        if 'ops' in self.groups:
            require(env, 'openssl')
        if self.modules:
            require(env, 'go')
            require(env, 'gofmt')
            if race and self.groups & {'policy', 'runtime', 'resources', 'student', 'exchange'}:
                require(env, run(env, ['go', 'env', 'CC']))
                if run(env, ['go', 'env', 'CGO_ENABLED']) != '1':
                    raise RuntimeError('Go 竞态检查需要可用的 C 编译器和 cgo')
            if probe_cache:
                for module in self.modules:
                    run(
                        env,
                        ['go', 'list', '-mod=readonly', '-deps', '-test', './...'],
                        cwd=ROOT / module,
                        message=f'请核对 {module}/go.mod 的 Go 版本和本机模块缓存',
                    )
        if 'LAB_TEST_PG_BIN' in env:
            if os.geteuid() == 0:
                raise RuntimeError('临时数据库需要使用普通 Linux 账号运行')
            pg_env = dict(env, LD_LIBRARY_PATH=env.get('LAB_TEST_PG_LIB', ''))
            for name in ('postgres', 'psql', 'initdb'):
                run(
                    pg_env,
                    [Path(env['LAB_TEST_PG_BIN']) / name, '--version'],
                    message=f'无法运行 {name}，请核对 LAB_TEST_PG_BIN 和 LAB_TEST_PG_LIB',
                )
        if self.groups & {'nextcloud', 'paper-roles'}:
            modules = run(env, [env['LAB_TEST_PHP'], '-m']).lower().splitlines()
            needed = {'curl', 'dom', 'gd', 'intl', 'mbstring', 'pdo_sqlite', 'xmlreader', 'xmlwriter', 'zip'}
            if missing := needed.difference(modules):
                raise RuntimeError('PHP CLI 缺少 ' + '、'.join(sorted(missing)))
            if probe_cache:
                with verified_bundle():
                    pass
                if {'accounts', 'nextcloud'} <= self.groups:
                    with verified_oidc():
                        pass
        if self.packages or 'cloud' in self.groups:
            self._node(env)

    def _node(self, env):
        require(env, 'node')
        current = re.match(r'v(\d+)\.(\d+)\.(\d+)', run(env, ['node', '--version']))
        for directory in self.packages:
            engine = json.loads((ROOT / directory / 'package.json').read_text())['engines']['node']
            minimum = re.fullmatch(r'>=(\d+)\.(\d+)(?:\.(\d+))?', engine)
            if (
                not minimum
                or not current
                or tuple(map(int, current.groups())) < tuple(map(int, minimum.groups('0')))
            ):
                raise RuntimeError(f'{directory} 需要 Node.js {engine}')
        if WEB in self.packages:
            require(env, 'npm')
            for name in ('vite', 'vitest', 'tsc'):
                if not os.access(ROOT / WEB / 'node_modules/.bin' / name, os.X_OK):
                    raise RuntimeError(f'缺少 {name}，请运行 npm ci --prefix {WEB}')
        if BROWSER in self.packages:
            run(
                env,
                ['node', '-e', f"require('./{BROWSER}/launch.cjs').browserTools()"],
                message=f'请核对浏览器依赖。可运行 npm ci --prefix {BROWSER} --ignore-scripts',
            )


def require(env, command):
    if not shutil.which(command, path=env['PATH']):
        raise RuntimeError(f'缺少 {command}，请按 scripts/review/README.md 准备对应工具')


def run(env, command, *, cwd=ROOT, message=None):
    result = subprocess.run(command, env=env, cwd=cwd, text=True, capture_output=True, timeout=60)
    if result.returncode:
        detail = result.stderr.strip().splitlines()
        raise RuntimeError(message or (detail[0] if detail else f'{command[0]} 无法运行'))
    return result.stdout.strip()

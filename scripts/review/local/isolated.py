"""Disposable PostgreSQL on a private Unix socket. No pre-existing DSN or service."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from urllib.parse import urlencode

from .scratch import Fixture, fixture_parent, go_build_cache

ROOT = Path(__file__).resolve().parents[3]
TOOLS = ROOT.parent / 'tools'
NODE = TOOLS / 'node/node-v22.20.0-linux-x64/bin'
PG_CACHE = ROOT.parent / 'tmp-pg/pg16/usr/lib'


def environment():
    # Keep dev hosts and real operator settings out of fixture processes.
    keys = ('HOME', 'PATH', 'USER', 'LANG', 'LC_ALL', 'TMPDIR', 'GOCACHE', 'GOPATH', 'GOMODCACHE', 'npm_config_cache')
    env = {key: os.environ[key] for key in keys if key in os.environ}
    bins = [str(path) for path in (TOOLS / 'go/bin', NODE) if path.is_dir()]
    env.update(PATH=os.pathsep.join(bins + [os.environ['PATH']]), GOPROXY='off', GOMAXPROCS='4', GOENV='off',
               GOTOOLCHAIN='local', NO_PROXY='localhost,127.0.0.1', npm_config_offline='true')
    return env


def review_environment(work):
    """Give the verifier an empty home. Share only the offline build caches."""
    env = environment()
    home = Path(work) / 'review-home'
    home.mkdir(mode=0o700)
    original = Path.home()
    cache = Path(os.environ.get('XDG_CACHE_HOME') or original / '.cache')
    if not env.get('GOCACHE'):
        env['GOCACHE'] = str(go_build_cache(work, cache / 'go-build'))
    env.setdefault('GOMODCACHE', str(Path(env.get('GOPATH', '').split(os.pathsep)[0] or original / 'go') / 'pkg/mod'))
    env.pop('GOPATH', None)
    env['npm_config_cache'] = os.environ.get('npm_config_cache') or str(original / '.npm')
    disabled = home / 'no-cluster'
    disabled.write_text('apiVersion: v1\nkind: Config\ncontexts: []\n')
    return dict(env, HOME=str(home), KUBECONFIG=str(disabled), TMPDIR=str(work))


def postgres_bin(env):
    custom = os.environ.get('LAB_TEST_PG_BIN')
    cached = PG_CACHE / 'postgresql/16/bin'
    if custom:
        folder = Path(custom).resolve()
        if library := os.environ.get('LAB_TEST_PG_LIB'):
            env['LD_LIBRARY_PATH'] = str(Path(library).resolve())
    elif (cached / 'postgres').is_file():
        env['LD_LIBRARY_PATH'] = str(PG_CACHE / 'x86_64-linux-gnu')
        folder = cached
    elif shutil.which('pg_config', path=env['PATH']):
        folder = Path(subprocess.check_output(['pg_config', '--bindir'], env=env, text=True).strip())
    else:
        raise RuntimeError('请安装 PostgreSQL 16 或将 LAB_TEST_PG_BIN 指向其 bin 目录')
    for name in ('postgres', 'psql', 'initdb'):
        if not os.access(folder / name, os.X_OK):
            raise RuntimeError(f'{folder} 中缺少可执行的 {name}，请核对 LAB_TEST_PG_BIN')
    return folder


@contextmanager
def postgres():
    env = environment()
    binary = postgres_bin(env)
    # Only the socket needs a short path. Database files can be much larger.
    with (tempfile.TemporaryDirectory(prefix='lab-pg-', dir='/tmp') as private,
          tempfile.TemporaryDirectory(prefix='lab-db-', dir=fixture_parent(Fixture.POSTGRES)) as work):
        data = Path(work) / 'data'
        dsn = 'postgres://labpolicy@/postgres?' + urlencode({'host': private, 'sslmode': 'disable'})
        env.update(LAB_POLICY_TEST_DSN=dsn, PATH=str(binary) + os.pathsep + env['PATH'])
        server_env = dict(env, HOME=str(work))
        subprocess.run([binary / 'initdb', '-D', data, '-U', 'labpolicy', '--encoding=UTF8', '--locale=C',
                        '--auth-local=trust', '--auth-host=reject', '--no-sync'],
                       env=server_env, stdout=subprocess.DEVNULL, check=True, timeout=40)
        with (Path(work) / 'startup.log').open('w') as log:
            process = subprocess.Popen([binary / 'postgres', '-D', data, '-h', '', '-k', private],
                                       env=server_env, stdout=log, stderr=subprocess.STDOUT)
            try:
                for _ in range(150):
                    if process.poll() is not None:
                        raise RuntimeError('test PostgreSQL exited during startup')
                    result = subprocess.run([binary / 'psql', '-X', dsn, '-Atc', 'SELECT 1'],
                                            env=server_env, capture_output=True, timeout=3)
                    if result.returncode == 0 and result.stdout.strip() == b'1':
                        break
                    time.sleep(0.1)
                else:
                    raise TimeoutError('test PostgreSQL startup')
                yield env
            finally:
                if process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)

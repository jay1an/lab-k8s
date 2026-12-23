"""Disposable PostgreSQL on a private Unix socket. No pre-existing DSN or service."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from urllib.parse import urlencode

from .scratch import fixture_parent

ROOT = Path(__file__).resolve().parents[3]
TOOLS = ROOT.parent / 'tools'
NODE = TOOLS / 'node/node-v22.20.0-linux-x64/bin'
PG_CACHE = ROOT.parent / 'tmp-pg/pg16/usr/lib'


def environment():
    # Keep dev hosts and real operator settings out of fixture processes.
    keys = ('HOME', 'PATH', 'USER', 'LANG', 'LC_ALL', 'TMPDIR', 'GOCACHE', 'GOPATH', 'GOMODCACHE')
    env = {key: os.environ[key] for key in keys if key in os.environ}
    bins = [str(path) for path in (TOOLS / 'go/bin', NODE) if path.is_dir()]
    env.update(PATH=os.pathsep.join(bins + [os.environ['PATH']]), GOPROXY='off', GOMAXPROCS='4', GOENV='off',
               GOTOOLCHAIN='local', NO_PROXY='localhost,127.0.0.1', npm_config_offline='true')
    return env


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
        raise RuntimeError('install PostgreSQL 16 or point LAB_TEST_PG_BIN at its bin directory')
    for name in ('postgres', 'psql', 'initdb'):
        if not os.access(folder / name, os.X_OK):
            raise RuntimeError(f'missing {name} in {folder}')
    return folder


@contextmanager
def postgres():
    env = environment()
    binary = postgres_bin(env)
    # Only the socket needs a short path. Database files can be much larger.
    with (tempfile.TemporaryDirectory(prefix='lab-pg-', dir='/tmp') as private,
          tempfile.TemporaryDirectory(prefix='lab-db-', dir=fixture_parent()) as work):
        data = Path(work) / 'data'
        dsn = 'postgres://labpolicy@/postgres?' + urlencode({'host': private, 'sslmode': 'disable'})
        env.update(LAB_POLICY_TEST_DSN=dsn, PATH=str(binary) + os.pathsep + env['PATH'])
        subprocess.run([binary / 'initdb', '-D', data, '-U', 'labpolicy', '--encoding=UTF8', '--locale=C',
                        '--auth-local=trust', '--auth-host=reject', '--no-sync'],
                       env=env, stdout=subprocess.DEVNULL, check=True, timeout=40)
        with (Path(work) / 'startup.log').open('w') as log:
            process = subprocess.Popen([binary / 'postgres', '-D', data, '-h', '', '-k', private],
                                       env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                for _ in range(150):
                    if process.poll() is not None:
                        raise RuntimeError('test PostgreSQL exited during startup')
                    result = subprocess.run([binary / 'psql', '-X', dsn, '-Atc', 'SELECT 1'],
                                            env=env, capture_output=True, timeout=3)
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

"""A disposable, offline Nextcloud. No access to real users, disks or credentials."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tarfile
import tempfile
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from .isolated import ROOT, environment
from .scratch import Fixture, fixture_parent

PAPERS = ROOT / 'deploy/coder-candidate/r45/thesis/lab_papers'
CLOUD = ROOT / 'deploy/platform/nextcloud'
EXCHANGE = ROOT / 'deploy/coder-candidate/r50/cloud/nextcloud/apps/lab_exchange_dav'
PACKAGE = 'nextcloud-34.0.6.tar.bz2'
PACKAGE_SHA = '1ecede06e7be89388c8c117eb2b7fe27a8b5171d2f5a57c6bc3247281a566389'


OIDC_PACKAGE = 'user_oidc-8.13.0.tar.gz'
OIDC_SHA = '6f13fa0477144a6812d8648626c64cee91807d1d0b60ca41424543086b9e2775'


def oidc_bundle():
    path = Path(os.environ.get('LAB_TEST_USER_OIDC', ROOT / 'target/tools' / OIDC_PACKAGE))
    if not path.is_file():
        raise RuntimeError(f'Point LAB_TEST_USER_OIDC to the local {OIDC_PACKAGE} release archive')
    return path.resolve()


@contextmanager
def verified_oidc():
    with oidc_bundle().open('rb') as source:
        if hashlib.file_digest(source, 'sha256').hexdigest() != OIDC_SHA:
            raise ValueError('Expected the pinned local user_oidc 8.13.0 archive')
        source.seek(0)
        yield source


def bundle():
    path = Path(os.environ.get('LAB_TEST_NEXTCLOUD', ROOT / 'target/tools' / PACKAGE))
    if not path.is_file():
        raise RuntimeError(f'Point LAB_TEST_NEXTCLOUD to the local {PACKAGE} release archive')
    return path.resolve()


@contextmanager
def verified_bundle():
    with bundle().open('rb') as source:
        if hashlib.file_digest(source, 'sha256').hexdigest() != PACKAGE_SHA:
            raise ValueError('Nextcloud archive differs from the pinned local test version')
        source.seek(0)
        yield source


def php_path():
    php = Path(os.environ.get('LAB_TEST_PHP') or shutil.which('php') or ROOT / 'target/tools/php')
    if not php.is_file() or not os.access(php, os.X_OK):
        raise RuntimeError('Install PHP CLI or set LAB_TEST_PHP to a local PHP executable.')
    return php.resolve()


class Instance:
    def __init__(self, private):
        self.root = private
        self.web = private / 'nextcloud'
        self.archive = private / 'archive'
        self.queue = private / 'queue'
        self.env = dict(environment(), HOME=str(private), TMPDIR=str(private))
        self.php = [str(php_path()), '-d', 'session.save_path=' + str(private / 'sessions'),
                    '-d', 'memory_limit=512M', '-d', 'opcache.enable_cli=0']
        users = ('admin', 'student', 'advisor', 'coadvisor', 'peer')
        self.passwords = {name: secrets.token_urlsafe(24) + 'Q!9a' for name in users}

    def unpack(self):
        with verified_bundle() as source, tarfile.open(fileobj=source, mode='r:bz2') as package:
            package.extractall(self.root, filter='data')
        for folder in ('sessions', 'data', 'archive', 'queue', 'papers'):
            (self.root / folder).mkdir(mode=0o700)
        for app in (PAPERS, CLOUD / 'portal_link', EXCHANGE):
            shutil.copytree(app, self.web / 'apps' / app.name, ignore=shutil.ignore_patterns('tests', '__pycache__'))

    def occ(self, *args, password=None):
        env = self.env if password is None else dict(self.env, OC_PASS=password)
        # Never write the install command, temporary credentials or config to logs.
        call = subprocess.run([*self.php, 'occ', '--no-interaction', *args], cwd=self.web,
                              env=env, capture_output=True, timeout=90)
        if call.returncode:
            raise RuntimeError(f'isolated occ {args[0]} failed ({call.returncode})')
        return call.stdout

    def setup(self):
        self.unpack()
        self.occ('maintenance:install', '--database=sqlite', '--admin-user=admin',
                 '--admin-pass=' + self.passwords['admin'], '--data-dir=' + str(self.root / 'data'))
        for setting in ('has_internet_connection', 'appstoreenabled', 'updatechecker', 'allow_user_to_change_display_name'):
            self.occ('config:system:set', setting, '--value=false', '--type=boolean')
        self.occ('app:disable', 'firstrunwizard')
        for name in ('files_external', 'lab_exchange_dav', 'portal_link', 'lab_papers'):
            self.occ('app:enable', name)
        for group in ('lab-students', 'advisors', 'archives'):
            self.occ('group:add', group)
        self.occ('group:adduser', 'archives', 'admin')
        for user, label, group in [('student', 'Student One', 'lab-students'),
                                   ('advisor', 'Teacher Two', 'advisors'),
                                   ('coadvisor', 'Teacher Three', 'advisors'),
                                   ('peer', 'Other Student', 'lab-students')]:
            self.occ('user:add', '--password-from-env', '--display-name', label, '--group', group, user,
                     password=self.passwords[user])
        settings = dict(v2_queue_root=self.queue, v2_receipt_root=self.archive / 'receipts',
                        v2_failure_root=self.archive / 'failures', v2_root=self.root / 'papers',
                        student_group='lab-students', teacher_group='advisors', admin_group='archives',
                        v2_enabled='true')
        for key, value in settings.items():
            self.occ('config:app:set', 'lab_papers', key, '--value=' + str(value))
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            self.address = '127.0.0.1:' + str(sock.getsockname()[1])
        self.base = 'http://' + self.address
        self.occ('config:system:set', 'trusted_domains', '1', '--value', self.address)

    def wait(self, server):
        client = build_opener(ProxyHandler({}))
        for _ in range(60):
            if server.poll() is not None:
                break
            try:
                with client.open(self.base + '/status.php', timeout=2) as result:
                    if result.status == 200:
                        return
            except (URLError, TimeoutError):
                time.sleep(0.15)
        raise RuntimeError('isolated Cloud did not start')


@contextmanager
def test_cloud(*, dav_resolve=None, cache_assets=False):
    if os.geteuid() == 0:
        raise RuntimeError('run test Cloud as an ordinary local user')
    with tempfile.TemporaryDirectory(prefix='lab-cloud-', dir=fixture_parent(Fixture.CLOUD)) as private:
        print('Isolated Cloud under', Path(private).parent, flush=True)
        app = Instance(Path(private))
        app.setup()
        if dav_resolve:
            app.env["W4_EXCHANGE_TEST_RESOLVE"] = dav_resolve
        router = [Path(__file__).resolve().parent / 'browser/paper-static.php'] if cache_assets else []
        server = subprocess.Popen([*app.php, '-S', app.address, *router], cwd=app.web, env=app.env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            app.wait(server)
            print('PASS isolated Nextcloud 34.0.6 and current files, paper and portal apps', flush=True)
            yield app
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()

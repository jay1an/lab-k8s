"""Exercise student, supervisor and administrator in one disposable Nextcloud."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[6]
sys.path.insert(0, str(ROOT / 'scripts/review'))
from local.browser_env import browser_environment
from local.cloud_instance import test_cloud
from local.paper_flow import Papers, check


def prepare(app):
    # Duplicate supervisor names must not turn into an arbitrary first choice.
    for key, name, group in (
        ('pendingstudent', '@pendingstudent 同学', 'lab-students'),
        ('namedstudent', '林文 同学', 'lab-students'),
        ('pendingteacher', '@pendingteacher 老师', 'advisors'),
        ('w4zero', 'No Advisor', 'lab-students'),
        ('w4same', 'Same Names Student', 'lab-students'),
        ('w4teacher', 'Teacher Two', 'advisors'),
    ):
        app.passwords[key] = secrets.token_urlsafe(24) + 'Q!9a'
        app.occ('user:add', '--password-from-env', '--display-name', name, '--group', group, key,
                password=app.passwords[key])
    data = app.root / 'datasets'
    data.mkdir()
    (data / 'existing.txt').write_bytes(b'public-read-only')
    app.occ('files_external:create', 'datasets', 'local', 'null::null', '--config', 'datadir=' + str(data),
            '--applicable-group=lab-students')
    mount, = json.loads(app.occ('files_external:list', '--output=json'))
    for setting, value in (('readonly', 'true'), ('enable_sharing', 'false')):
        app.occ('files_external:option', str(mount['mount_id']), setting, value)
    app.occ('files:scan', '--all')
    with ExitStack() as sessions:
        manager = Papers(app, 'admin', sessions)
        manager.call('/assign', {'studentUid': 'student', 'advisorUids[]': 'advisor', 'reason': 'local QA'})
        manager.call('/assign', {'studentUid': 'w4same', 'advisorUids[]': ['advisor', 'w4teacher'],
                                 'reason': 'local same-name QA'})
        for key, teacher in (('pendingstudent', 'advisor'), ('namedstudent', 'pendingteacher')):
            manager.call('/assign', {'studentUid': key, 'advisorUids[]': teacher, 'reason': 'profile check'})
        student = Papers(app, 'student', sessions)
        documents = app.base + '/remote.php/dav/files/student/Documents'
        result = student.web.request('MKCOL', documents, timeout=15, allow_redirects=False)
        check(result.status_code in (201, 405), 'Documents setup failed')
        upload = student.web.put(documents + '/import-personal.txt', data=b'personal-import',
                                 timeout=15, allow_redirects=False)
        check(upload.status_code == 201, 'personal fixture upload failed')
        redirect = student.web.get(app.base + '/index.php/apps/portal_link/', allow_redirects=False, timeout=15)
        check(redirect.status_code == 303 and redirect.headers.get('Location') == 'https://coder.lab.apple1ab.site/lab/',
              'unexpected portal redirect')
    print('PASS student, advisors, admin, read-only dataset and portal link', flush=True)


def run(app, output):
    output.mkdir(exist_ok=True, parents=True)
    with browser_environment(dict(app.env, TMPDIR=tempfile.gettempdir()), app.web) as env:
        fixture = {'base': app.base, 'passwords': app.passwords}
        subprocess.run(['node', HERE / 'real-ui.cjs', output.resolve()], cwd=app.root, env=env, timeout=720,
                       check=True, input=json.dumps(fixture), text=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    with test_cloud() as app:
        prepare(app)
        run(app, args.screenshots or app.root / 'screens')


if __name__ == '__main__':
    main()

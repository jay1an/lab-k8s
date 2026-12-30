"""Before a Cloud release, rehearse uploads, cached forms and the pinned receiver.

Requires local Git history. Runs in the disposable Cloud used by nextcloud.py.
The tested versions never connect to a live installation or its storage.
"""

from contextlib import ExitStack, contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
import select
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'operations'), str(HERE)]
from r59.cloud import runtime_file
from r71.versions import PAPER_CURRENT, PAPER_PREVIOUS, R95_SOURCE
from local.browser_env import browser_environment
from local.cloud_instance import CLOUD, PAPERS, ROOT, test_cloud
from local.paper_flow import FILES, Papers, check, verify

PREVIOUS = '4bc52c187ade75078dd8a7a4aac41547939bba27'
BEFORE_REVIEW_DIFF = 'f6e3e66d0d2238e4bf314135c577a2547cacc5a4'
BEFORE_DATE_FIX = '25e970ef5020b4138769bbe3e9fe8d462d4ab1dc'
BROWSER = HERE / 'local/papers.cjs'
RECEIVER = CLOUD / 'paper_archive'


def unpack(temp, source=PREVIOUS):
    paths = [PAPERS, BROWSER, RECEIVER]
    archive = subprocess.check_output(
        ['git', '-C', ROOT, 'archive', source, '--', *(p.relative_to(ROOT) for p in paths)], timeout=30
    )
    with tarfile.open(fileobj=BytesIO(archive), mode='r:') as tar:
        tar.extractall(temp, filter='data')
    return [temp / p.relative_to(ROOT) for p in paths]


@contextmanager
def previous_code(live, old, temp):
    # Only trees in the synthetic instance. No browser requests during either rename.
    saved = temp / ('saved-' + live.name)
    live.rename(saved)
    try:
        shutil.copytree(old, live)
        yield
    finally:
        if live.exists():
            shutil.rmtree(live)
        saved.rename(live)


def crossing_upload(app, deployed, previous):
    prefix, suffix = b'a' * (1024 * 1024), b'last nine'
    body = prefix + suffix
    init = {'path': '原始数据/观测.dat', 'size': len(body), 'sha256': sha256(body).hexdigest()}
    with ExitStack() as sessions:
        with previous_code(deployed, previous, app.root):
            admin, user = (Papers(app, name, sessions) for name in ('admin', 'student'))
            admin.call(
                '/assign', {'studentUid': 'student', 'advisorUids[]': ['advisor'], 'reason': '换版验收'}
            )
            draft = user.call(
                '/papers',
                {'title': '换版中续传', 'authors[]': 'Student One', 'advisor': 'advisor'},
                status=201,
            )
            url = '/papers/' + draft['id']
            key = {'uploadId': user.call(url + '/files/init', init)['uploadId']}
            user.call(url + '/files/chunk', prefix, params={**key, 'offset': 0})
            check('pendingUploads' not in user.call(url), 'old PHP was not loaded')
        pending = user.call(url)['pendingUploads']
        check(pending == [{**init, **key, 'offset': len(prefix)}], 'checkpoint was lost on upgrade')
        check(user.call(url + '/files/init', init)['offset'] == len(prefix), 'cannot resume prior upload')
        user.call(url + '/files/chunk', suffix, params={**key, 'offset': len(prefix)})
        item = user.call(url + '/files/complete', {**key, **init})
        content = user.call(url + '/download', params={'fileId': item['fileId']}, download=True)
        check(content == body and not user.call(url)['pendingUploads'], 'material changed during upgrade')
        print('PASS previous PHP and session to current PHP, preserved first MiB and resumed 9 bytes')


def crossing_metadata(app, deployed, previous):
    """Exercise the previous form's redundant year and a draft reopened after rollback."""
    with ExitStack() as sessions:
        student = Papers(app, 'student', sessions)
        date = '2024-02-29'
        with previous_code(deployed, previous, app.root):
            draft = student.call('/papers', {'title': '由旧表单保存', 'authors[]': 'Student One',
                                 'publicationStatus': 'planned', 'publishedAt': date, 'year': 2026}, status=201)
            url = '/papers/' + draft['id']
            check(draft['publishedAt'] == date, 'expected a pre-upgrade hidden date')
        check(student.call(url)['publishedAt'] is None, 'legacy hidden date leaked through')
        published = student.act(draft, 'save', 'draft', publicationStatus='published',
                                publishedAt=date, year=2026)
        check(published['year'] == 2024, 'stale form overrode the actual date')
        with previous_code(deployed, previous, app.root):
            after = student.act(published, 'save', 'draft', notes='回退仍能编辑')
            check(after['year'] == 2024, 'rollback lost the publication year')
        planned = student.act(after, 'save', 'draft', publicationStatus='planned', publishedAt=date, year=2026)
        check(planned['year'] is None and planned['publishedAt'] is None, 'stale form left a non-public date')
        print('PASS legacy form, hidden date, rollback edit and stale client resave')


def staged_uploads(app, deployed, older):
    """Preserve pre-existing multiple parts, including a rollback in the middle of an upload."""
    parts = (b'first' * 1024, b'second' * 1024, b'final')
    content = b''.join(parts)
    with ExitStack() as sessions:
        student = Papers(app, 'student', sessions)
        draft = student.call('/papers', {'title': '跨版本分片', 'authors[]': 'Student One'}, status=201)
        url = '/papers/' + draft['id']

        def send(start, payload):
            student.call(url + '/files/chunk', payload, params={**key, 'offset': start})

        def finish():
            item = student.call(url + '/files/complete', key)
            actual = student.call(url + '/download', params={'fileId': item['fileId']}, download=True)
            check(actual == content and not student.call(url)['pendingUploads'], 'changed upload on rollback')

        for mode in ('upgrade', 'rollback', 'both'):
            init = {'path': '02-原始数据/' + mode + '.csv', 'size': len(content),
                    'sha256': sha256(content).hexdigest(), 'version': draft['version']}
            if mode == 'upgrade':
                with previous_code(deployed, older, app.root):
                    key = {'uploadId': student.call(url + '/files/init', init)['uploadId']}
                    send(0, parts[0])
                    send(len(parts[0]), parts[1])
                send(len(parts[0]), parts[1])
                send(len(parts[0] + parts[1]), parts[2])
                finish()
            else:
                key = {'uploadId': student.call(url + '/files/init', init)['uploadId']}
                send(0, parts[0])
                if mode == 'rollback':
                    send(len(parts[0]), parts[1])
                with previous_code(deployed, older, app.root):
                    if mode == 'both':
                        send(len(parts[0]), parts[1])
                    else:
                        send(len(parts[0] + parts[1]), parts[2])
                        finish()
                if mode == 'both':
                    send(len(parts[0] + parts[1]), parts[2])
                    finish()
            print('PASS upload byte comparison on', mode)


def crossing_review(app, deployed, installed, legacy):
    """An interrupted rollout must preserve feedback and not invent a comparison."""
    with ExitStack() as sessions:
        admin, student, advisor = (Papers(app, actor, sessions) for actor in ('admin', 'student', 'advisor'))
        admin.call('/assign', {'studentUid': 'student', 'advisorUids[]': ['advisor'], 'reason': '本地升级验收'})
        draft = student.call('/papers', {'title': '跨版本送审', 'authors[]': 'Student One',
                                         'advisor': 'advisor'}, status=201)
        url = '/papers/' + draft['id']
        for path, content in FILES.items():
            student.upload(url, path, content)
        review = student.act(student.call(url), 'submit', 'review')
        advisor.web.headers['X-Lab-Paper-Operation'] = 'd' * 32
        returned = advisor.act(review, 'return', 'returned', reason='请补充数据说明')
        del advisor.web.headers['X-Lab-Paper-Operation']
        with previous_code(deployed, installed, app.root):
            prior = student.call(url)
            check('lastDecision' not in prior and 'reviewBaseline' not in prior, 'private review data in old view')
            check(prior['revision'] == returned['revision'], 'rollback lost the latest review')
            student.act(prior, 'save', 'returned', notes='已补充')
        current = student.act(student.call(url), 'submit', 'review')
        check(advisor.call(url)['reviewChanges'] == {'fields': ['notes'], 'materials': []}, 'rollback edit missed')
        with previous_code(deployed, installed, app.root):
            pending = advisor.act(current, 'return', 'returned', reason='请补充代码说明')
        review = student.act(pending, 'submit', 'review')
        check(advisor.call(url)['reviewChanges'] == {'fields': [], 'materials': []}, 'rollback lost a valid baseline')
        with previous_code(deployed, legacy, app.root):
            pending = advisor.act(review, 'return', 'returned', reason='旧版退回，核对材料')
        review = student.act(pending, 'submit', 'review')
        check(advisor.call(url)['reviewChanges'] is None, 'used a baseline from an earlier round')
        pending = advisor.act(review, 'return', 'returned', reason='结束试用')
        draft = student.act(pending, 'withdraw', 'draft', version=pending['version'], intent='finish')
        with previous_code(deployed, installed, app.root):
            saved = student.act(draft, 'save', 'draft', notes='回退后可继续编辑')
        student.compare(saved)
        check(any(e['action'] == 'finish' for e in student.call(url)['history']), 'rollback lost finish history')
        print('PASS rollback edits, legacy return, resubmission diff and retained files after finish')


def cached_upgrade(app, deployed, previous, legacy):
    """Switch only the disposable application, between navigations in one browser."""
    env = dict(app.env, TMPDIR=tempfile.gettempdir())
    with browser_environment(env, app.web) as browser_env, subprocess.Popen(
        ['node', HERE / 'local/browser/paper-cache.cjs'], cwd=app.root,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=browser_env, text=True,
    ) as browser:
        def visit(name, first=False):
            fixture = {'base': app.base, 'name': name}
            if first:
                fixture['password'] = app.passwords['student']
            print(json.dumps(fixture), file=browser.stdin, flush=True)
            ready, _, _ = select.select([browser.stdout], [], [], 55)
            check(ready and browser.stdout.readline().strip() == 'ok', 'cache transition failed at ' + name)
            print('PASS cached browser', name)

        try:
            with previous_code(deployed, legacy, app.root):
                visit('legacy', first=True)
            with previous_code(deployed, previous, app.root):
                visit('installed')
            visit('candidate')
            asset = deployed / 'js/r46/exports.js'
            original = asset.read_bytes()
            try:
                asset.write_bytes(original + b'\n// test a module-only change\n')
                visit('one module changed')
            finally:
                asset.write_bytes(original)
            visit('candidate')
            with previous_code(deployed, previous, app.root):
                visit('installed')
            visit('candidate')
            browser.stdin.close()
            check(browser.wait(timeout=15) == 0, 'cache browser failed')
        finally:
            if browser.poll() is None:
                browser.terminate()


def cached_form(app, deployed, previous, browser):
    # Serve the exact old assets against the current PHP. The old browser tests
    # include save, upload, move, submit, withdraw and reload on three viewports.
    env = dict(app.env, TMPDIR=tempfile.gettempdir())
    fixture = {'base': app.base, 'password': app.passwords['student']}
    (browser.parent / 'browser').symlink_to(HERE / 'local/browser', target_is_directory=True)
    with (
        previous_code(deployed / 'js', previous / 'js', app.root),
        previous_code(deployed / 'css', previous / 'css', app.root),
        browser_environment(env, app.web) as browser_env,
    ):
        subprocess.run(
            ['node', browser, app.root],
            cwd=app.root,
            env=browser_env,
            timeout=180,
            check=True,
            input=json.dumps(fixture),
            text=True,
        )


def sources(folder):
    return {
        file.relative_to(folder): sha256(file.read_bytes()).digest()
        for file in folder.rglob('*')
        if file.is_file() and runtime_file(file.relative_to(folder))
    }


def main():
    os.umask(0o077)
    with test_cloud(cache_assets=True) as app:
        target, _, _ = unpack(app.root / 'candidate', PAPER_CURRENT)
        check(sources(target) == sources(PAPERS), 'local application differs from release')
        previous, browser, receiver = unpack(app.root / 'prior')
        deployed = app.web / 'apps/lab_papers'
        crossing_upload(app, deployed, previous)
        r95, _, _ = unpack(app.root / 'multipart', R95_SOURCE)
        staged_uploads(app, deployed, r95)
        installed, installed_browser, _ = unpack(app.root / 'installed', PAPER_PREVIOUS)
        legacy, legacy_browser, _ = unpack(app.root / 'legacy', BEFORE_DATE_FIX)
        crossing_metadata(app, deployed, legacy)
        staged_uploads(app, deployed, legacy)
        staged_uploads(app, deployed, installed)
        cached_upgrade(app, deployed, installed, legacy)
        verify(app, receiver=receiver / 'cli.py')
        print('PASS prior receiver, current submission and receipt')
        cached_form(app, deployed, previous, browser)
        cached_form(app, deployed, legacy, legacy_browser)
        cached_form(app, deployed, installed, installed_browser)
        before_review, _, _ = unpack(app.root / 'before-review-diff', BEFORE_REVIEW_DIFF)
        crossing_review(app, deployed, installed, before_review)


if __name__ == '__main__':
    main()

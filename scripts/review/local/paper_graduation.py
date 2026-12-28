"""Check retirement using only a disposable Cloud and synthetic papers."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import fcntl
import time
from hashlib import sha256
import json
import subprocess
import sys

from .cloud_instance import CLOUD
from .paper_flow import FILES, Papers, check


def cli(app, body):
    program = "require 'lib/base.php'; \\OC_App::loadApps(); " + body
    result = subprocess.run([*app.php, '-r', program], cwd=app.web, env=app.env,
                            capture_output=True, check=True, text=True, timeout=20)
    return result.stdout.strip()


def competing_submit(app, student, draft):
    """Pause just after the CLI takes the owner lock, then wait for HTTP's paper lock."""
    program = r"""
        require 'lib/base.php';
        \OC_App::loadApps();
        $config = \OCP\Server::get(\OCP\IConfig::class);
        $state = new \OCA\LabPapers\Workflow\ArchiveState($config);
        $gate = new \OCA\LabPapers\Workflow\GraduationGate($state, 'peer');
        echo "locked\n";
        if (trim((string) fgets(STDIN)) === 'commit') echo $gate->reserve();
    """
    pid = draft['id']
    with ThreadPoolExecutor(max_workers=1) as pool, subprocess.Popen(
        [*app.php, '-r', program], cwd=app.web, env=app.env, stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as process:
        try:
            check(process.stdout.readline().strip() == 'locked', 'graduation did not lock peer')
            submit = pool.submit(student.call, f'/papers/{pid}/submit', {'revision': draft['revision']}, status=409)
            with (app.root / 'papers/locks' / (pid + '.lock')).open() as handle:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    try:
                        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        break
                    fcntl.flock(handle, fcntl.LOCK_UN)
                    time.sleep(0.01)
                else:
                    raise AssertionError('submit did not wait for the graduation check')
            out, _ = process.communicate('commit\n', timeout=10)
            check(process.returncode == 0 and out.strip() == 'clear', 'other papers blocked graduation')
            submit.result(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()


def verify_graduation(app):
    def reserve():
        return cli(app, r"""
            $config = \OCP\Server::get(\OCP\IConfig::class);
            $state = new \OCA\LabPapers\Workflow\ArchiveState($config);
            echo (new \OCA\LabPapers\Workflow\GraduationGate($state, 'peer'))->reserve();
        """)

    def cycle(success=True):
        command = [sys.executable, '-IB', CLOUD / 'paper_archive/cli.py',
                   '--archive-root', app.archive, '--cycle', '--queue-root', app.queue]
        run = subprocess.run(command, cwd=app.root, env=app.env, timeout=20, capture_output=True)
        check(run.returncode == 0 and json.loads(run.stdout)['failed'] == int(not success),
              'unexpected receiver result')

    with ExitStack() as sessions:
        admin, student, advisor = (Papers(app, user, sessions) for user in ('admin', 'peer', 'advisor'))
        admin.call('/assign', {'studentUid': 'peer', 'advisorUids[]': ['advisor'], 'reason': '离校验收'})
        paper = student.call('/papers', {'title': '离校前的论文', 'authors[]': 'Other Student',
                                         'advisor': 'advisor'}, status=201)
        pid = paper['id']
        url = '/papers/' + pid
        for path, content in FILES.items():
            student.upload(url, path, content)
        draft = student.call(url)
        competing_submit(app, student, draft)
        marker = app.root / 'papers/locks' / ('student-' + sha256(b'peer').hexdigest() + '.closing')
        marker.write_text('1')  # lost preflight, reservation expires
        review = student.act(draft, 'submit', 'review')
        check(reserve() == 'papers_review', 'review ignored')
        returned = advisor.act(review, 'return', 'returned', reason='请复核数据')
        check(reserve() == 'papers_returned', 'returned paper ignored')
        review = student.act(returned, 'submit', 'review')
        before = {p.name: p.read_bytes() for p in (app.root / 'papers/sequences').glob('*.json')}
        check('approve' not in admin.call(url)['actions'], 'unnamed reviewer offered approval')
        admin.call(url + '/approve', {'revision': review['revision']}, status=409)
        check(before == {p.name: p.read_bytes() for p in (app.root / 'papers/sequences').glob('*.json')}
              and not (app.queue / pid).exists(), 'rejected action allocated an archive number or queue entry')
        app.occ('user:disable', 'peer')
        check('return' not in admin.call(url)['actions'], 'retired student offered a return')
        admin.call(url + '/return', {'revision': review['revision'], 'reason': '补交'}, status=409)
        cli(app, r"""\OCP\Server::get(\OCP\IUserManager::class)->get('admin')->setDisplayName('Archive Operator');""")
        queued = admin.act(review, 'approve', 'queued')
        check(reserve() == 'papers_queued', 'unconfirmed receipt ignored')
        # Corrupt only a disposable queue file. A failed job must be visible and block retirement.
        name = next(iter(FILES))
        path = app.queue / pid / 'v1/files' / name
        path.write_bytes(b'bad')
        cycle(success=False)
        failed = admin.call(url)
        check(failed['state'] == 'failed' and failed['archiveFailure'] and reserve() == 'papers_failed',
              'missing failure or retirement interlock')
        path.write_bytes(FILES[name])
        cycle()
        receipt = app.archive / 'receipts' / pid / 'v1.json'
        saved = receipt.read_bytes()
        original = receipt.with_name('original')
        receipt.rename(original)
        for field, value in (
            ('totalBytes', 0), ('version', '1x'), ('version', True), ('fileCount', str(len(FILES))),
            ('archivedAt', '2099-01-02T03:04:05Z'), ('archivedAt', '2001-02-30T03:04:05Z'),
            ('archivedAt', '2001-02-03T03:04:05Z'), ('archivedAt', '2020-02-03T03:04:05+08:00'),
        ):
            receipt.write_text(json.dumps({**json.loads(saved), field: value}))
            view = admin.call(url)
            check(view.get('receiptStatus') == 'invalid' and view['state'] == 'queued',
                  f'incorrect {field} accepted in paper detail')
            check(reserve() == 'papers_queued', f'incorrect {field} allowed retirement')
        original.replace(receipt)
        archived = admin.call(url)
        check(archived['state'] == 'archived' and archived['number'] == queued['number']
              and reserve() == 'clear', 'corrected receipt blocked retirement')
        admin.compare(archived)
        print('PASS graduation guard, retries, missing names, retired student, verified receipt and admin approval')

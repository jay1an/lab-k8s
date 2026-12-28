"""Exercise approval interruptions only inside the synthetic Cloud."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json

from .paper_flow import FILES, Papers, check
from .paper_graduation import cli


def review_document(student):
    paper = student.call('/papers', {'title': '归档交接验证', 'authors[]': 'Student One',
                                     'advisor': 'advisor'}, status=201)
    url = '/papers/' + paper['id']
    for path, content in FILES.items():
        student.upload(url, path, content)
    return url, student.act(student.call(url), 'submit', 'review')


def check_allocator(app, year):
    # Separate PHP processes, under a controlled clock, on both sides of the year boundary.
    def allocate(time):
        return cli(app, r"""
            $archive = new \OCA\LabPapers\Workflow\ArchiveState(\OCP\Server::get(\OCP\IConfig::class));
            $row = [];
            \OCA\LabPapers\Workflow\ArchiveNumber::assign($archive, $row, new \DateTimeImmutable('%s'));
            $copy = $row;
            \OCA\LabPapers\Workflow\ArchiveNumber::assign($archive, $copy, new \DateTimeImmutable('+1 year'));
            if ($row !== $copy) exit(1);
            echo $row['number'];
        """ % time)

    times = [f'{year}-12-31T15:59:59Z', f'{year}-12-31T16:00:00Z']
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(allocate, times * 4))
    check(len(set(rows)) == 8 and all(r.startswith(f'LAB-{year + i % 2}-') for i, r in enumerate(rows)),
          'concurrent approvals duplicated a number or lost the Singapore year')
    print('PASS concurrent number reservations across years and immutable reissue')


def check_counters(app, student, advisor, year):
    counter = app.root / f'papers/sequences/{year}.json'
    before = counter.read_bytes()
    url, review = review_document(student)
    for invalid in (b'{', b'{"next":1}', b'{"next":0}', b'{"next":true}', b'{"next":"7"}', None):
        if invalid is None:
            counter.unlink()
        else:
            counter.write_bytes(invalid)
        advisor.call(url + '/approve', {'revision': review['revision']}, status=503)
        check((counter.read_bytes() if counter.exists() else None) == invalid, 'counter silently reset')
        check(not (app.queue / review['id'] / 'v1').exists(), 'bad sequence was published')
        check(student.call(url)['state'] == 'review', 'invalid number changed state')
    counter.write_bytes(before)
    queued = advisor.act(review, 'approve', 'queued')
    expected = json.loads(before)['next']
    check(queued['number'] == f'LAB-{year}-{expected:04d}', 'unexpected number after recovery')
    print('PASS damaged, missing and stale counters refused without resetting or publishing')


def check_interruptions(app, student, advisor, admin):
    url, review = review_document(student)
    papers = app.root / 'papers/papers'
    metadata = papers / (review['id'] + '.json')
    before = metadata.read_bytes()
    folder = app.queue / review['id']
    queue = folder / 'v1'
    stage = folder / '.pending-v1'
    mode = papers.stat().st_mode
    papers.chmod(0o500)
    try:
        advisor.call(url + '/approve', {'revision': review['revision']}, status=503)
    finally:
        papers.chmod(mode)
    check(before == metadata.read_bytes() and not queue.exists() and not stage.exists(),
          'an uncommitted approval leaked a batch')
    draft = student.act(review, 'withdraw', 'draft')
    review = student.act(draft, 'submit', 'review')
    before = metadata.read_bytes()
    accepted = advisor.act(review, 'approve', 'queued')
    saved = metadata.read_bytes()
    marker = queue / 'READY'
    original = marker.read_bytes()
    # Simulate a legacy crash after publication but before saving the decision.
    metadata.write_bytes(before)
    check('withdraw' not in student.call(url)['actions'], 'legacy batch still withdrawable')
    student.call(url + '/withdraw', {'revision': review['revision']}, status=409)
    advisor.call(url + '/approve', {'revision': review['revision']}, status=409)
    check(metadata.read_bytes() == before and marker.read_bytes() == original, 'legacy batch overwritten')
    # Simulate the opposite ordering, a committed decision still awaiting its one rename.
    metadata.write_bytes(saved)
    queue.rename(stage)
    stalled = student.call(url)
    check(stalled['state'] == 'failed' and not stalled['actions'], 'decision unlocked before publication')
    student.call(url + '/withdraw', {'revision': stalled['revision']}, status=409)
    check('retry' in advisor.call(url)['actions'], 'retry not offered')
    staged = stage / 'files' / next(iter(FILES))
    material = staged.read_bytes()
    staged.write_bytes(b'x' * len(material))
    admin.call(url + '/approve', {'revision': stalled['revision']}, status=503)
    check(not queue.exists() and metadata.read_bytes() == saved, 'inconsistent retry published')
    staged.write_bytes(material)
    retried = admin.act(stalled, 'approve', 'queued')
    again = admin.act(retried, 'approve', 'queued')
    check(again['number'] == retried['number'] == accepted['number'] and marker.read_bytes() == original,
          'retry changed the decision or issued a different number')
    manifest = json.loads((queue / 'manifest.json').read_bytes())
    check(manifest['approvedBy']['uid'] == 'advisor' and not stage.exists(), 'retry replaced original reviewer')
    print('PASS write failure, legacy conflict, locked post-decision retry and original signatory')


def verify_handoff(app):
    with ExitStack() as sessions:
        admin, student, advisor = (Papers(app, name, sessions) for name in ('admin', 'student', 'advisor'))
        admin.call('/assign', {'studentUid': 'student', 'advisorUids[]': ['advisor'], 'reason': '归档交接验证'})
        _, review = review_document(student)
        accepted = advisor.act(review, 'approve', 'queued')
        year = accepted['archiveYear']
        check_allocator(app, year + 1)
        check_counters(app, student, advisor, year)
        check_interruptions(app, student, advisor, admin)

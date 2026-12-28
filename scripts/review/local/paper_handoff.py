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


def verify_handoff(app):
    with ExitStack() as sessions:
        admin, student, advisor = (Papers(app, name, sessions) for name in ('admin', 'student', 'advisor'))
        admin.call('/assign', {'studentUid': 'student', 'advisorUids[]': ['advisor'], 'reason': '归档交接验证'})
        _, review = review_document(student)
        accepted = advisor.act(review, 'approve', 'queued')
        year = accepted['archiveYear']
        check_allocator(app, year + 1)
        check_counters(app, student, advisor, year)

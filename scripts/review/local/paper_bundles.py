"""Exercise the real read-only bundle command, delayed to expose polling races."""
from io import BytesIO
import json
import os
from pathlib import Path
import shlex
import sys
import time
from zipfile import ZipFile


def wait_for(ready):
    until = time.monotonic() + 15
    while not ready():
        if time.monotonic() > until:
            raise AssertionError('delayed bundle worker timed out')
        time.sleep(0.05)


def delayed_worker(request):
    repo = Path(__file__).resolve().parents[3]
    sys.path[:0] = [str(repo / 'deploy/platform/nextcloud'), str(repo / 'scripts/operations/control02')]
    from paper_v2_runtime import bundle

    private = request.parents[2]
    request.with_suffix('.started').touch()
    wait_for((private / 'release-worker').exists)
    if (private / 'fail-worker').exists():
        raise RuntimeError('fixture internal diagnostic')
    bundle(request, private / 'papers', private / 'archive')


def verify_bundles(app, paper, admin, student, expected):
    from .paper_checks import check

    command = shlex.join([sys.executable, '-IB', str(Path(__file__).resolve())])
    for key, value in [('v2_bundle_command', command), ('v2_archive_root', str(app.archive))]:
        app.occ('config:app:set', 'lab_papers', key, '--value=' + value)

    jobs = app.root / 'papers/exports'
    outputs = app.root / 'papers/export-files'
    source = dict(paperId=paper['id'], version=paper['version'])
    exact = [dict(source, revision=paper['revision'])]
    valid = {'type': 'bundle', 'items': json.dumps(exact)}

    student.call('/exports', valid, status=403)
    admin.call('/exports', {'type': 'bundle'}, status=400)
    admin.call('/exports', {'type': 'bogus'}, status=400)
    for invalid in ('bad', '[]', '{}', '[null]', json.dumps([source, source]), json.dumps([source, {}]),
                    json.dumps([dict(source, version=True)]), json.dumps([dict(source, version='2-old')])):
        admin.call('/exports', dict(type='bundle', items=invalid), status=400)
    for stale in (dict(source, version=paper['version'] - 1), dict(source, version=paper['version'] + 1),
                  dict(source, revision=0), dict(source, paperId='a' * 32)):
        admin.call('/exports', dict(type='bundle', items=json.dumps([source, stale]) if 'revision' not in stale
                                    else json.dumps([stale])), status=409)
    check(not list(jobs.glob('*.job.json')), 'invalid selection started a bundle')
    job = admin.call('/exports', valid, status=202)
    label = job['id']
    endpoint = '/exports/' + label
    request = jobs / (label + '.job.json')
    index = jobs / (label + '.json')
    original = index.read_bytes()
    wait_for(request.with_suffix('.started').exists)
    try:
        for _ in range(2):
            running = admin.call(endpoint)
            check(running['state'] == 'running' and not running['downloadUrl'], 'premature download')
            check(not {'log', 'pid', 'output'} & running.keys(), 'export leaked server details')
        admin.call(endpoint + '/download', status=409)
        student.call(endpoint, status=403)
        # Spreadsheet creation triggers expiry, even while a separate ZIP is queued.
        sheet = admin.call('/exports', {'type': 'ledger', 'items': json.dumps(exact)}, status=202)
        check(sheet['count'] == 1 and sheet['state'] == 'done', 'explicit sheet did not match selection')
        mine = admin.call('/exports', {'type': 'ledger', 'scope': 'mine'}, status=202)
        check(mine['count'] == 0, 'admin personal scope expanded to all papers')
        check(index.read_bytes() == original and request.is_file(), 'poll or expiry destroyed pending input')
    finally:
        (app.root / 'release-worker').touch()
    wait_for((jobs / (label + '.exit')).is_file)
    done = admin.call(endpoint)
    check(done['state'] == 'done' and done['processed'] == 1, 'read-only bundle worker failed')
    student.call(endpoint + '/download', status=403)
    raw = admin.call(endpoint + '/download', download=True)
    check(raw == admin.call(endpoint + '/download', download=True), 'not repeatable')
    prefix = f"{paper['id']}/v{paper['version']}/"
    with ZipFile(BytesIO(raw)) as packed:
        check(packed.testzip() is None and 'export-manifest.json' in packed.namelist(), 'broken export')
        check(all('/' not in name or name.startswith(prefix) for name in packed.namelist()), 'extra paper')
        for name, body in expected.items():
            check(packed.read(prefix + name) == body, 'wrong version or bytes')
    check(index.read_bytes() == original, 'GET rewrote job record')

    # Expiry must delete only the matching old record and companions.
    stale = json.loads(original)
    stale['createdAt'] = '2001-01-01T00:00:00+00:00'
    index.write_text(json.dumps(stale))
    os.utime(index, (1, 1))
    admin.call(endpoint, status=404)
    (app.root / 'fail-worker').touch()
    failed = admin.call('/exports', valid, status=202)
    failed_url = '/exports/' + failed['id']
    wait_for((jobs / (failed['id'] + '.exit')).is_file)
    result = admin.call(failed_url)
    check(result['state'] == 'failed' and not result['downloadUrl'], 'worker failure hidden')
    check('diagnostic' not in result['message'] and str(app.root) not in result['message'], 'leaked log')
    admin.call(failed_url + '/download', status=409)
    for path in (index, request, outputs / (label + '.zip'), jobs / (label + '.log'), jobs / (label + '.exit')):
        check(not path.exists(), 'expired bundle retained')
    check(admin.call('/exports/' + sheet['id'])['state'] == 'done', 'other job expired')
    (app.root / 'fail-worker').unlink()
    print('PASS exact archive selection, delayed worker, concurrent polls, real ZIP, failure and seven-day expiry')


if __name__ == '__main__':
    delayed_worker(Path(sys.argv[1]))

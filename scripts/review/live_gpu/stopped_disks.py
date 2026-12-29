"""Check mounted disk readings with the dedicated QA workspace stopped.

Projects allows updates but forbids deleting from Cloud. Exercise changes
only on a pre-verified QA fixture, restore the original bytes with If-Match,
and remove only the test's new exchange file. No workspace is started.
"""

from datetime import datetime
import os
import re
import time
from uuid import uuid4

from live_gpu.accept import get, identity
from qa_dav import PROJECTS, require

MIB = 1 << 20
EXCHANGE = '我的实验文件'


def readings(session):
    home = identity(session)['home']
    scope = get(session, '/me/storage-access')
    require(scope['projects'] and scope['cloud_exchange'], 'both Cloud folders are required')
    rows = home.get('disk_usage'), scope.get('exchange_usage')
    for item in rows:
        require(
            item and item['source'] == 'kubelet' and item['status'] in ('fresh', 'stale'),
            'no stopped workspace sample',
        )
        require(
            0 < item['free_files'] <= item['files'] and item['available_bytes'] > 32 * MIB,
            'too little disk space for a test',
        )
        age = time.time() - datetime.fromisoformat(item['observed_at']).timestamp()
        require(-2 <= age <= 360, 'collection stalled')
    return rows


def wait(session, previous=None, direction=1):
    start = time.monotonic()
    while time.monotonic() - start < 330:
        latest = readings(session)
        if all(row['status'] == 'fresh' for row in latest):
            if previous is None:
                return latest
            changes = [
                (new['used_bytes'] - old['used_bytes']) / MIB for new, old in zip(latest, previous)
            ]
            space = [
                (old['available_bytes'] - new['available_bytes']) / MIB
                for new, old in zip(latest, previous)
            ]
            if all(new['observed_at'] > old['observed_at'] for new, old in zip(latest, previous)) and all(
                abs(actual - size * direction) <= 1
                for readings_ in (changes, space)
                for actual, size in zip(readings_, (4, 8))
            ):
                print(
                    'PASS used and free space, Home and Exchange deltas in MiB',
                    *(round(v, 2) for v in changes),
                    'seconds',
                    round(time.monotonic() - start),
                )
                return latest
        # Kubelet, the collector and the in-pod projection refresh independently.
        # During that interval a correctly timestamped prior reading is legitimate.
        time.sleep(7)
    raise RuntimeError('usage change not observed before deadline')


def transfer(files, session, name, original):
    require(re.fullmatch(r'picker-[a-f0-9]{12}/settings\.txt', name), 'unexpected QA fixture name')
    require(0 < len(original) <= 4 * MIB, 'invalid QA fixture size')
    project = PROJECTS + '/' + name
    exchange = EXCHANGE + '/quota-check-' + uuid4().hex + '.bin'
    version = files.confirm(project, original)
    require(version and version != '*' and not files.exists(exchange), 'unexpected probe state')
    before = wait(session)
    larger = original + os.urandom(4 * MIB)
    contents = os.urandom(8 * MIB)
    files.call('PUT', project, [204], data=larger, headers={'If-Match': version})
    try:
        files.confirm(project, larger)
        files.call('PUT', exchange, [201], data=contents, headers={'If-None-Match': '*'})
        try:
            files.confirm(exchange, contents)
            full = wait(session, before)
        finally:
            token = files.confirm(exchange, contents)
            require(token and token != '*', 'missing Exchange version')
            files.call('DELETE', exchange, [204], headers={'If-Match': token})
            require(not files.exists(exchange), 'exchange probe retained')
    finally:
        token = files.confirm(project, larger)
        require(token and token != '*', 'missing project version')
        files.call('PUT', project, [204], data=original, headers={'If-Match': token})
        files.confirm(project, original)
    wait(session, full, -1)
    print('PASS stopped QA measurements, original project restored, Exchange probe removed')

"""Exercise bytes, not just successful requests, on the isolated Cloud."""
from hashlib import sha256

from .paper_checks import check


def verify_uploads(student, app, url):
    files = url + '/files/'
    source = app.root / 'papers/uploads'
    prepared = app.root / 'papers/papers'
    content = b'header\n' + b'1,2\n' * (2 * 1024 * 1024) + b'4,5\n'
    size = len(content)
    args = dict(path='02-原始数据/续传.csv', size=size, sha256=sha256(content).hexdigest())
    step = student.call(files + 'init', args)
    block = step['chunkSize']
    check(block == 5 * 1024 * 1024 and block < size, 'large block size')
    key = {'uploadId': step['uploadId']}
    folder = source / key['uploadId']
    chunk = files + 'chunk'
    part = {**key, 'offset': 0}
    # A changed replay, a gap, and a response lost after the confirmed prefix.
    student.call(chunk, b'bad', params={**key, 'offset': 1}, status=409)
    student.call(chunk, content[:block + 1], params=part, status=409)
    first = student.call(chunk, content[:block], params=part)
    check(first == {'offset': block}, 'first offset')
    check(student.call(chunk, content[:block], params=part) == first, 'duplicate chunk')
    student.call(chunk, b'changed', params=part, status=409)
    # A stale suffix after a simulated crash must not be part of the next checkpoint.
    body = folder / 'part-00000000'
    body.write_bytes(content[:block - 1])
    student.call(chunk, content[block:], params={**key, 'offset': block}, status=503)
    check(student.call(files + 'init', args)['offset'] == block, 'truncated body advanced offset')
    body.write_bytes(content[:block])
    with body.open('ab') as file:
        file.write(b'x' * (size - block + 2))
    check(student.call(files + 'init', args)['offset'] == block, 'uncommitted suffix')
    check(student.call(chunk, content[block:], params={**key, 'offset': block})['offset'] == size, 'resume append')
    check(list(folder.iterdir()) == [body] and body.read_bytes() == content, 'continuous upload body')
    existing = body.stat().st_ino
    checkpoint = (source / (key['uploadId'] + '.json')).read_bytes()
    # A failed metadata write must not consume acknowledged bytes.
    permissions = prepared.stat().st_mode
    prepared.chmod(0o500)
    try:
        student.call(files + 'complete', key, status=503)
    finally:
        prepared.chmod(permissions)
    check(student.call(files + 'init', args)['offset'] == size and body.read_bytes() == content, 'failed commit consumed data')
    item = student.call(files + 'complete', key)
    target = app.root / 'papers/files' / url.split('/')[-1] / item['fileId']
    check(item['sha256'] == args['sha256'] and target.read_bytes() == content, 'stored material')
    check(target.stat().st_ino == existing and target.stat().st_nlink == 1, 'hard link promotion')
    check(not folder.exists() and student.call(files + 'complete', key) == item, 'duplicate finish')
    # The decision was committed, but the server disappeared before removing the journal.
    orphan = source / (key['uploadId'] + '.json')
    orphan.write_bytes(checkpoint)
    check(not student.call(url)['pendingUploads'], 'stale journal surfaced')
    student.call(files + 'complete', {'uploadId': ''}, status=400)
    student.call(files + 'delete', {'fileId': item['fileId']})
    check(not orphan.exists() and not student.call(url)['pendingUploads'], 'delete revived stale transfer')
    zero = student.call(files + 'init', {'path': '04-实验代码/.keep', 'size': 0})
    empty = student.call(files + 'complete', {'uploadId': zero['uploadId']})
    check(empty['size'] == 0 and empty['sha256'] == sha256(b'').hexdigest(), 'empty material')
    student.call(files + 'delete', {'fileId': empty['fileId']})
    print('PASS contiguous upload, duplicate bytes, interrupted append and commit, idempotent finish and empty file')

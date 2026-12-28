"""Exercise partial revision commits in the local Cloud."""
import json

from .paper_checks import check


def recover_revision(app, student, paper):
    url = '/papers/' + paper['id']
    revision = {'revision': paper['revision']}
    papers = app.root / 'papers/papers'
    metadata = papers / (paper['id'] + '.json')
    before = metadata.read_bytes()
    snapshot = app.root / 'papers/versions' / paper['id'] / ('v%d' % paper['version'])
    student.call(url + '/save', {'revision': str(paper['revision']) + 'x', 'notes': 'invalid'}, status=409)
    student.call(url + '/files/init', {
        'version': str(paper['version']) + 'x', 'path': 'wrong.txt', 'size': 0,
    }, status=409)
    check(metadata.read_bytes() == before, 'malformed generation accepted')

    mode = papers.stat().st_mode
    papers.chmod(0o500)
    try:
        student.call(url + '/revise', revision, status=503)
    finally:
        papers.chmod(mode)
    check(metadata.read_bytes() == before, 'interrupted revision advanced the source')
    pending = student.call(url)
    check(pending['revisionPending'] and 'revise' in pending['actions']
          and not {'save', 'submit'} & set(pending['actions']), 'interruption did not leave a retry')
    student.call(url + '/save', dict(revision, notes='too late'), status=409)
    student.call(url + '/submit', revision, status=409)
    student.call(url + '/files/init', {'path': 'late.txt', 'size': 0}, status=409)
    record = snapshot / 'snapshot.json'
    previous = record.read_bytes()
    info = json.loads(previous)
    original_entry = info['versions'][-1]
    # Neither an inconsistent metadata record nor a changed material may be overwritten on retry.
    record.write_text(json.dumps(dict(info, title='changed')))
    student.call(url + '/revise', revision, status=503)
    check(json.loads(record.read_bytes())['title'] == 'changed', 'overwrote conflicting snapshot')
    record.write_bytes(previous)
    material = snapshot / next(f['path'] for f in info['files'] if not f['isDir'])
    original = material.read_bytes()
    material.write_bytes(b'X' * len(original))
    student.call(url + '/revise', revision, status=503)
    check(metadata.read_bytes() == before and material.read_bytes() != original, 'damaged snapshot accepted')
    material.write_bytes(original)
    inode = material.stat().st_ino
    result = student.act(paper, 'revise', 'draft', reason='修订论文')
    check(result['versions'][-1] == original_entry and material.stat().st_ino == inode
          and record.read_bytes() == previous and not result['revisionPending'], 'snapshot was rewritten')
    student.call(url + '/revise', revision, status=409)
    print('PASS exact revision preconditions, interrupted snapshot, metadata/byte conflicts and safe retry')
    return result

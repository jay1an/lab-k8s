"""Production entry points for the restricted R46 receiver and the read-only export mount."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from paper_archive.archive import ArchiveStore
from paper_archive.export import export_versions

NAS = Path('/mnt/nas/research-archive')
STORE = NAS/'manifests/lab-papers-v2'
DATA = NAS/'nextcloud-data/lab_papers_v2'
APP = Path('/archive-store/nextcloud-data/lab_papers_v2')
READ = Path('/paper-archive-v2')


def check(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def directory(p):
    check(p.resolve(strict=True) == p and p.is_dir() and p.stat().st_uid == os.getuid(), 'unsafe directory')


def bundle(path, data, archive):
    # Only the controller may choose versions. Never load code or paths supplied by a job.
    match = re.fullmatch(r'([0-9a-f]{32})\.job\.json', path.name)
    check(match and path.parent == data/'exports' and path.resolve(strict=True) == path
          and path.is_file() and path.stat().st_uid == os.getuid(), 'invalid job')
    directory(data/'export-files')
    directory(archive)
    job = json.loads(path.read_bytes())
    dest = data/'export-files'/(match[1]+'.zip')
    check(job['jobId'] == match[1] and job['output'] == str(dest)
          and job['archiveRoot'] == str(archive) and not os.path.lexists(dest), 'unexpected job paths')
    items = job['items']
    check(isinstance(items, list) and items and all(
        re.fullmatch('[0-9a-f]{32}', i['paperId']) and type(i['version']) is int
        and i['version'] > 0 for i in items), 'invalid version selection')
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        tree = Path(tmp)/'tree'
        export_versions(archive, items, tree)
        stage = Path(tmp)/'result.zip'
        with zipfile.ZipFile(stage, 'x', zipfile.ZIP_DEFLATED) as z:
            for p in sorted(tree.rglob('*')):
                if p.is_file():
                    z.write(p, p.relative_to(tree).as_posix())
        os.link(stage, dest)


def exercise(parent):
    with tempfile.TemporaryDirectory(prefix='.r46-trial-', dir=parent) as temp:
        root = Path(temp)
        store = root/'archive'
        queue = root/'queue'
        paper = os.urandom(16).hex()
        batch = queue/paper/'v1'
        name = '01-论文材料/演练.txt'
        payload = b'R46 synthetic archive check'
        f = batch/'files'/name
        f.parent.mkdir(parents=True)
        f.write_bytes(payload)
        def person(role):
            return dict(uid=role, login=role, name=role)
        m = dict(schema=2, paperId=paper, version=1, number='LAB-2026-0001', archiveYear=2026,
                 owner=person('student'), advisor=person('advisor'), approvedBy=person('advisor'),
                 approvedAt='2026-01-01T00:00:00+00:00', metadata={'title':'synthetic'},
                 files=[dict(path=name, size=len(payload), sha256=hashlib.sha256(payload).hexdigest())])
        raw = json.dumps(m).encode()
        (batch/'manifest.json').write_bytes(raw)
        (batch/'READY').write_text(hashlib.sha256(raw).hexdigest()+'\n')
        receiver = ArchiveStore(queue, store)
        check(receiver.process_queue()['archived'] == 1, 'archive failed')
        check(receiver.process_queue()['idempotent'] == 1, 'duplicate receipt')
        result = receiver.verify_archive()
        check(result['ok'] and result['checked'] == 1, 'archive verification failed')
        (root/'exports').mkdir()
        (root/'export-files').mkdir()
        key = os.urandom(16).hex()
        job = root/'exports'/(key+'.job.json')
        out = root/'export-files'/(key+'.zip')
        job.write_text(json.dumps(dict(jobId=key, output=str(out), archiveRoot=str(store),
                                       items=[dict(paperId=paper, version=1)])))
        bundle(job, root, store)
        with zipfile.ZipFile(out) as z:
            check(z.testzip() is None and z.read(paper+'/v1/'+name) == payload, 'export mismatch')
        print('PASS isolated receive, repeat, receipt, verification, ZIP and byte comparison')


def main(args):
    os.umask(0o077)
    if args == ['trial']:
        return exercise(None)
    check(os.getuid() == os.getgid() == 99, 'expected service identity')
    if len(args) == 2 and args[0] == 'bundle':
        check(os.statvfs(READ).f_flag & os.ST_RDONLY, 'archive must be read-only')
        return bundle(Path(args[1]), APP, READ)
    check(os.uname().nodename == 'lab-control-01', 'unexpected receiver host')
    import subprocess
    check(subprocess.check_output(['findmnt','-n','-T',str(NAS),'-o','SOURCE,FSTYPE'],text=True).split()
          == ['192.168.1.201:/nas','nfs4'], 'NAS unavailable')
    for p in (NAS, STORE.parent, DATA.parent):
        directory(p)
    if args == ['prepare']:
        exercise(STORE.parent)
        for p in (STORE, DATA, DATA/'queue'):
            p.mkdir(mode=0o700, exist_ok=True)
            directory(p)
            check(not p.stat().st_mode & 0o077, 'private permissions required')
        check(not any((DATA/'queue').iterdir()), 'queue not empty')
    for p in (STORE, DATA, DATA/'queue'):
        directory(p)
    receiver = ArchiveStore(DATA/'queue', STORE)
    if args == ['cycle']:
        result = receiver.process_queue()
        print({k: result[k] for k in ('archived','idempotent','failed')})
        check(not result['failed'], 'failed batches')
    elif args in (['prepare'], ['audit']):
        result = receiver.verify_archive()
        check(result['ok'], 'archive audit failed')
        print('PASS protected archive, verified batches', result['checked'])
    else:
        raise SystemExit('invalid action')


if __name__ == '__main__':
    main(sys.argv[1:])

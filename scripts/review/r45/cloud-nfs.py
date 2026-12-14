"""Synthetic publication on the control node's NAS, outside every live library."""
import contextlib
import io
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

Publisher = runpy.run_path(str(Path(__file__).resolve().parents[3] /
                               'deploy/platform/nextcloud/library/publisher.py'))['Publisher']


def verify(base):
    with tempfile.TemporaryDirectory(prefix='.r45-library-qa-', dir=base) as tmp:
        root = Path(tmp)
        print('Temporary directory UID/GID/mode', root.stat().st_uid, root.stat().st_gid, oct(root.stat().st_mode & 0o777))
        if root.stat().st_mode & 0o077 or (root.stat().st_uid, root.stat().st_gid) not in {(os.getuid(), os.getgid()), (99, 99)}:
            raise RuntimeError('Unexpected test directory owner or mode')
        for folder in ('datasets', 'models', 'stage', 'inbox'):
            (root/folder).mkdir()
        for student in ('first', 'second'):
            for name in ('datasets', 'models'):
                path = root/'inbox'/student/'files/Library Uploads'/name/'nested/sample.bin'
                path.parent.mkdir(parents=True)
                path.write_bytes(student.encode())
        job = Publisher(root/'inbox', root, root/'stage', root/'state',
                        ['first', 'second'], settle_seconds=0)
        with contextlib.redirect_stdout(io.StringIO()):
            first = job.process()
            again = job.process()
        if (first['published'], first['conflict'], again['already-published']) != (2, 2, 2):
            raise RuntimeError('Publication results unexpected')
        for name in ('datasets', 'models'):
            sample = root/name/'nested/sample.bin'
            if sample.read_bytes() != b'first' or sample.stat().st_mode & 0o777 != 0o644:
                raise RuntimeError('Bytes or permissions changed')
        if any((root/'stage').iterdir()):
            raise RuntimeError('Staging files remain')
    print('PASS synthetic publication, conflict, retry, cleanup. UID', os.getuid())


if __name__ == '__main__':
    base = Path('/mnt/nas')
    if os.getuid() == 0:
        raise SystemExit('Run without root')
    for folder in (base, base/'datasets', base/'models'):
        source = subprocess.check_output(['findmnt', '-n', '-T', folder, '-o', 'SOURCE,FSTYPE'], text=True)
        if source.split() != ['192.168.1.201:/nas', 'nfs4'] or folder.resolve() != folder:
            raise SystemExit('Unexpected NAS source')
    verify(base)

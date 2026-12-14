"""Synthetic follow-up checks. Run from corresponding checkout."""
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock


def library():
    sys.path.insert(0, str(Path.cwd() / 'deploy/platform/nextcloud/library'))
    from test_publisher import Fixture
    f = Fixture()
    try:
        f.put('u1', 'models', 'weights', b'model')
        flag = f.root / 'refresh'
        hook = [sys.executable, '-c', """
from pathlib import Path
import sys
p = Path(sys.argv[1])
p.write_text((p.read_text() if p.exists() else '') + 'x')
sys.exit(int(len(p.read_text()) == 1))
""", str(flag)]
        f.make_publisher(['u1'], refresh_command=hook).process()
        assert flag.read_text() == 'x'
        f.put('u1', 'models', 'revoked', b'private')
        f.make_publisher([], refresh_command=hook, submit_group='students',
                         submit_members_command=[sys.executable, '-c', 'print(\'{"students":[]}\')']).process()
        assert not (f.nas / 'models/revoked').exists()
        assert flag.read_text() == 'xx', 'last member left, pending refresh not retried'
    finally:
        shutil.rmtree(f.root)


def thesis():
    sys.path.insert(0, str(Path.cwd() / 'deploy/coder-candidate/r45/thesis'))
    import nextcloud_thesis as api
    with TemporaryDirectory() as tmp, patch.object(api, 'dav_files', return_value=['MANIFEST.json']), \
            patch.object(api.requests, 'get', return_value=Mock(content=b'student data')):
        result = api.archive('http://127.0.0.1', 'teacher', 'fixture', 's1', tmp)
        dest = Path(tmp) / 's1'
        if result['status'] != 'queued_for_watcher':
            assert not dest.exists()
            return
        manifest = json.loads((dest / 'MANIFEST.json').read_bytes())
        assert all(f['name'] != 'MANIFEST.json' for f in manifest['files']), 'queued metadata replaced submitted bytes'


if __name__ == '__main__':
    {'W1': library, 'W2': thesis}[sys.argv[1]]()

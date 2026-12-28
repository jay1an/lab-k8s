"""Check local recovery from a single pinned COPY layer without cached software."""

import hashlib
import io
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'deploy/workspace-images/cpu-dev'))
import restore_context as cpu


def add(archive, path, *, link=''):
    info = tarfile.TarInfo(str(path))
    if link:
        info.type = tarfile.SYMTYPE
        info.linkname = link
    else:
        info.mode = 0o755
        info.size = 1
    archive.addfile(info, io.BytesIO(b'x'))


class CpuBuildContext(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(cpu, 'ROOT', self.root))
        (self.root / cpu.NODE.parent).mkdir(parents=True)
        for source in ('Dockerfile', 'codex-wrapper.sh', cpu.NODE):
            (self.root / source).touch()
        self.archive = self.root / 'cpu.tar'
        self.work = self.root / 'scratch'
        self.work.mkdir()
        self.context = self.work / 'context'

    def fixture(self, *, other=False, complete=True, corrupt=False):
        content = io.BytesIO()
        with tarfile.open(fileobj=content, mode='w:gz') as layer:
            for tool in ('claude', 'codex', 'dsh'):
                if tool == 'dsh' and not complete:
                    continue
                node = cpu.AGENTS / 'node_modules'
                add(layer, node / tool / 'entry')
                add(layer, node / '.bin' / tool, link=f'../{tool}/entry')
            if other:
                add(layer, 'opt/another-project/file')
        blob = content.getvalue()
        digest = hashlib.sha256(blob).hexdigest()
        with tarfile.open(self.archive, mode='w') as image:
            info = tarfile.TarInfo('blobs/sha256/' + digest)
            info.size = len(blob)
            image.addfile(info, io.BytesIO(bytes(len(blob)) if corrupt else blob))
            add(image, 'unrelated')
        return digest

    def test_new_context_contains_only_recovered_tools_and_current_build_inputs(self):
        cpu.recover(self.archive, self.fixture(), self.work)
        self.assertEqual(list(self.work.iterdir()), [self.context])
        self.assertEqual({p.name for p in self.context.iterdir()}, {'Dockerfile', 'codex-wrapper.sh', 'offline'})
        self.assertEqual((self.context / 'offline/agents/node_modules/.bin/dsh').read_bytes(), b'x')

    def test_reject_before_publishing(self):
        for opts, msg in [({'corrupt': True}, 'digest'), ({'other': True}, 'unexpected'),
                          ({'complete': False}, 'dsh')]:
            with self.subTest(options=opts), self.assertRaisesRegex(ValueError, msg):
                cpu.recover(self.archive, self.fixture(**opts), self.work)
            self.assertEqual(list(self.work.iterdir()), [])


if __name__ == '__main__':
    unittest.main()

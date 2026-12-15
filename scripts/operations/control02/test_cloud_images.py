import hashlib
import io
import json
from pathlib import Path
import runpy
import tarfile
import unittest
from unittest.mock import patch

node = runpy.run_path(str(Path(__file__).with_name('cloud_node.py')))
target = runpy.run_path(str(Path(__file__).with_name('cloud_target.py')))
tag = 'example:test'


class ImageCheck(unittest.TestCase):
    def setUp(self):
        self.data = {}

        def put(obj):
            raw = json.dumps(obj).encode()+b'\n'
            digest = 'sha256:'+hashlib.sha256(raw).hexdigest()
            self.data[digest] = raw
            return digest

        self.config = put(dict(os='linux', architecture='amd64', rootfs={'diff_ids':['one']}))
        self.manifest = put(dict(config={'digest':self.config}, layers=[{'digest':'layer'}]))
        self.root = put(dict(manifests=[dict(platform=dict(os='linux', architecture='amd64'),
                                             digest=self.manifest)]))
        self.source = {'config':self.config, 'id':self.root}

    def export(self, tags):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode='w') as archive:
            rows = [{'RepoTags':tags, 'Config':'config.json'}]
            for path, raw in [('manifest.json', json.dumps(rows).encode()), ('config.json',self.data[self.config])]:
                entry = tarfile.TarInfo(path)
                entry.size = len(raw)
                archive.addfile(entry, io.BytesIO(raw))
        return node['configs'](buf, {tag:self.root})[tag]

    def verify(self, root, layers=('layer',)):
        with patch('subprocess.check_output', side_effect=lambda cmd, **kw: self.data[cmd[-1]]), \
                patch('builtins.print'):
            target['verify_image'](tag, self.source, root, set(layers))

    def test_export_and_index(self):
        self.assertEqual(self.export(['docker.io/library/'+tag]), self.source)
        self.verify(self.root)

    def test_direct_manifest(self):
        self.assertEqual(self.export([tag]), self.source)
        self.verify(self.manifest)

    def test_wrong_tag(self):
        with self.assertRaisesRegex(RuntimeError, 'ambiguous'):
            self.export(['example:other'])

    def test_wrong_config(self):
        self.source['config'] = self.root
        with self.assertRaisesRegex(RuntimeError, 'config mismatch'):
            self.verify(self.root)

    def test_corrupt_config(self):
        self.data[self.config] += b' '
        with self.assertRaisesRegex(RuntimeError, 'corrupt content'):
            self.verify(self.root)

    def test_missing_layer(self):
        with self.assertRaisesRegex(RuntimeError, 'missing layers'):
            self.verify(self.root, [])


if __name__ == '__main__':
    unittest.main()

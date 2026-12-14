"""Run from W1. No actual root, OCC, NAS, or account access."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from subprocess import CompletedProcess

sys.path.insert(0, str(Path.cwd() / 'deploy/platform/nextcloud/library'))
import test_provision as fixture


class ApplyChecks(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        inventory = [{'mount_id': i, 'mount_point': '/' + name,
                      'configuration': {'datadir': str(root/'nas'/name)},
                      'applicable_groups': ['lab-students'],
                      'options': {'readonly': True, 'enable_sharing': False}}
                     for i, name in enumerate(('datasets', 'models'), 1)]
        cfg = fixture.Tests().config(root, inventory, {'lab-students': ['u1']})
        self.p = fixture.prov.Provision(cfg)
        self.files = root/'data/u1/files'
        self.files.mkdir(parents=True)
        for target in (patch.object(fixture.prov.os, 'geteuid', return_value=0),
                       patch.object(fixture.prov.os, 'chown')):
            target.start()
            self.addCleanup(target.stop)

    def test_layout(self):
        expected = self.p.plan()['upload_dirs']
        self.p.apply()
        self.assertTrue(all(Path(p).is_dir() for p in expected),
                        list(self.files.rglob('*')))

    def test_readonly_failure(self):
        run = fixture.prov.run

        def fail(args):
            if 'files_external:option' in args and 'readonly' in args:
                return CompletedProcess(args, 1, '', 'simulated readonly failure')
            return run(args)

        with patch.object(fixture.prov, 'run', fail):
            try:
                result = self.p.apply()
            except RuntimeError:
                return
            self.assertFalse(result.get('applied'), 'reported success despite failed readonly')


if __name__ == '__main__':
    unittest.main()

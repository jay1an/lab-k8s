"""Single-account lifecycle review with synthetic OCC reads/writes only."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

cloud = Path(sys.argv.pop(1)).resolve() / 'deploy/coder-candidate/r50/cloud'
sys.path.insert(0, str(cloud / 'tools'))
import exchange_ctl as ctl
import exchange_revoke as revoke
import nextcloud_external as nc


class Review(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / 'state'
        self.user = 'a' * 64
        examples = cloud / 'examples'
        self.record, self.expected = (self.state.parent / k for k in ('record', 'expected'))
        for p, name in [(self.record, 'single-record'), (self.expected, 'single-expected')]:
            p.write_text((examples / (name + '.json')).read_text().replace('nc-1', self.user))
        ctl.render_single(self.record, self.expected, examples/'options.production.json', self.state)
        self.plan = json.loads((self.state/'plan.json').read_text())
        self.nc = self.plan['nextcloud']
        self.mount = dict(mount_id=982, mount_point='我的实验文件', applicable_users=[self.user],
                          applicable_groups=[], storage=r'OCA\Files_External\Storage\DAV',
                          authentication_type='password::password',
                          configuration=dict(host=self.nc['host'], root=self.nc['root'], secure='true'))

    def test_lifecycle(self):
        for phase in ('active', 'revoked'):
            if phase == 'revoked':
                ctl.revoke_state(self.state)
            report = ctl.verify_single(self.state, self.record, self.expected)
            self.assertEqual(report['errors'], [])
            self.assertEqual(report['mode'], phase)

    def test_replaced_mount(self):
        ctl.revoke_state(self.state)
        self.mount['configuration'].update(host='https://other.invalid', root='/other')
        mounts = [self.mount]
        writes = []

        def occ(args):
            if args[0] == 'files_external:list':
                return SimpleNamespace(stdout=json.dumps(mounts))
            if args[0] == 'lab_exchange_dav:list':
                return SimpleNamespace(stdout='[]')
            writes.append(args[0])
            if args[0] == 'files_external:delete':
                mounts.clear()
            return SimpleNamespace(stdout='{}')

        try:
            nc.remove_mount(occ, self.state)
        except nc.OccError:
            pass
        self.assertEqual(writes, [], 'changed mount must be left alone')

    def test_journal_different_id(self):
        grant = revoke._build_grant(self.plan, 1, 981, False)
        with self.assertRaises(revoke.Conflict):
            revoke._mount_state([self.mount], grant)

    def test_journal_backend_drift(self):
        grant = revoke._build_grant(self.plan, 1, 982, False)
        with self.assertRaises(revoke.Conflict):
            revoke._mount_state([self.mount], grant)


if __name__ == '__main__':
    unittest.main(verbosity=2)

"""Real provisioning/fragment rendering across users; no root or NFS writes."""
import tempfile
import unittest
from pathlib import Path

from fakes import FakeKube, FakeQuota, LocalTree, USER, USER2, platform_config
from lab_storage import config, model, provisioner
import nfs_export


class CoordinatorNFSDelivery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        cfg = platform_config(self.tmp.name)
        cfg['nfsExport']['enabled'] = True
        self.cfg = config.validate(cfg)
        self.fragment = Path(self.cfg['nfsExport']['exportsFile'])
        self.client = FakeKube()
        for uid in (USER, USER2):
            self.client.namespaces[model.namespace_for(uid)] = uid
        exporter = nfs_export.ExportManager(self.fragment, execute=True, runner=self.exportfs)
        self.service = provisioner.Provisioner(self.cfg, FakeQuota(), LocalTree(), self.client,
                                               sleep=lambda _: None, exporter=exporter)

    def exportfs(self, args):
        return self.fragment.read_text() if args == ['exportfs', '-v'] else ''

    def create(self, uid, task):
        return self.service.provision({'task_id': task, 'coder_user_id': uid, 'username': 'qa', 'quota_mib': 32})

    def test_second_home_preserves_first_home_export(self):
        self.create(USER, 'export-first')
        self.create(USER2, 'export-second')
        content = self.fragment.read_text()
        for uid in (USER, USER2):
            path = self.cfg['storage']['storage_root'] + '/users/' + model.id32(uid) + '/home'
            self.assertIn(path, content)

    def test_exportfs_multiline_readback_is_verified(self):
        path = self.cfg['storage']['storage_root'] + '/users/' + model.id32(USER) + '/home'
        entry = {'path': path, 'clients': ['10.0.0.213/32'], 'readOnly': False}
        table = path + '\n\t\t10.0.0.213/32(' + ','.join(nfs_export.options(False)) + ')\n'
        self.assertTrue(nfs_export.verify_table([entry], table)['ok'])

    def test_missing_export_readback_does_not_complete_task(self):
        self.service.exporter.runner = lambda args: ''
        with self.assertRaises(provisioner.ProvisioningError):
            self.create(USER, 'unverified-export')

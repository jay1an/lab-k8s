"""Synthetic-only checks against four committed worker trees."""
import configparser
import json
import sys
import unittest
import subprocess
import tempfile
from pathlib import Path
import yaml

sys.path.insert(0, 'deploy/platform')
from exchange_longhorn import contract, verify

def load(path):
    return json.loads(Path(path).read_text())

class Joint(unittest.TestCase):
    def setUp(self):
        self.rows = load('docs/coordination/workers/r50-exchange/fixtures.json')
        self.row = self.rows[0]
        self.obs = load('deploy/platform/exchange_longhorn/tests/observation.example.json')

    def test_backup_unit(self):
        unit = configparser.ConfigParser(strict=False, interpolation=None)
        unit.read('deploy/platform/exchange_longhorn/schedule/lab-exchange-backup.service')
        service = unit['Service']
        self.assertEqual(service['ProtectSystem'], 'strict')
        self.assertEqual(service['ReadWritePaths'], '/var/lib/lab-exchange-backup')
        self.assertEqual(service['ReadOnlyPaths'], '/var/lib/lab-exchange/current')
        self.assertNotIn('ReadWritePaths', unit['Unit'])
        self.assertNotIn('ReadOnlyPaths', unit['Unit'])

    def test_pending_only(self):
        pending = [{k: r[k] for k in ('binding', 'namespace', 'pending')} for r in self.rows]
        c = contract.candidate(pending, True)
        self.assertEqual(c['objects'][0]['pending'], self.row['pending'])

    def test_disabled(self):
        c = contract.candidate(self.rows, True)
        c['objects'][0]['binding']['enabled'] = False
        self.assertFalse(verify.verify(c, self.row['ready'], self.obs)['publishable'])

    def test_observation(self):
        c = contract.candidate(self.rows, True)
        result = verify.verify(c, self.row['ready'], self.obs)
        self.assertTrue(result['publishable'])
        expected = load('services/lab-policy/internal/store/r50samples/r50_exchange_observation.json')
        self.assertEqual(result.get('policy_observation'), expected)

    def test_pending_cli_to_policy_and_cloud(self):
        cli = [sys.executable, '-IB', 'deploy/platform/exchange_longhorn/cli.py']
        with tempfile.TemporaryDirectory() as tmp:
            rows = Path(tmp)/'rows.json'
            pending = [{k: r[k] for k in ('binding', 'namespace', 'pending')} for r in self.rows]
            rows.write_text(json.dumps(pending))
            candidate = Path(tmp)/'candidate.json'
            subprocess.check_output(cli+['candidate', '--rows', rows, '--enable', '--output', candidate])
            output = json.loads(subprocess.check_output(cli+[
                'verify', '--candidate', candidate, '--storage-id', self.row['binding']['storage_id'],
                '--observation', 'deploy/platform/exchange_longhorn/tests/observation.example.json']))
        self.assertTrue(output['publishable'])
        self.assertEqual(output['policy_observation'], load(
            'services/lab-policy/internal/store/r50samples/r50_exchange_observation.json'))
        cloud = load('deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/plan.json')
        self.assertEqual(output['ready']['exchange'], cloud['exchange'])

    def test_helper_output_keys(self):
        # Static handoff smoke check. A real helper execution is also required.
        root = Path('services/lab-policy/cmd/lab-policy-helper')
        src = ''.join(p.read_text() for p in root.glob('*.go') if not p.name.endswith('_test.go'))
        for key in ('exchange_ready','exchange_storage_id','exchange_claim','exchange_generation'):
            self.assertTrue(key in src, 'missing helper field ' + key)

    def test_dav(self):
        spec = yaml.safe_load(Path('deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/manifests/deployment.yaml').read_text())
        self.assertEqual(spec['metadata']['namespace'], self.row['namespace'])
        pod = spec['spec']['template']
        self.assertEqual(pod['metadata']['labels']['lab.example/storage-id'], self.row['binding']['storage_id'])
        self.assertEqual(pod['metadata']['labels'].get('lab.example/exchange-generation'), str(self.row['binding']['generation']))

if __name__ == '__main__':
    unittest.main(verbosity=2)

"""No cluster access. Verify that a template change invalidates the catalog."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from compute_fleet import COMPUTE
from workspace_components import catalog
from recovery02.kube import GuardError


class Components(unittest.TestCase):
    def setUp(self):
        self.inventory = json.loads(catalog.INVENTORY.read_text())

    def test_effective_versions_match_approved_templates(self):
        catalog.validate(self.inventory)
        gpu = next(entry for entry in self.inventory if entry['pool'] != 'cpu')
        self.assertEqual(gpu['packages']['torch'], gpu['tools']['PyTorch'])
        self.assertTrue(all('pip' in e['packages'] for e in self.inventory))

    def test_do_not_describe_an_unknown_build(self):
        for key in ('template_version_id', 'image_digest', 'environment', 'pool', 'jupyter'):
            with self.subTest(key=key), self.assertRaises(GuardError):
                entries = deepcopy(self.inventory)
                entries[0][key] = 'other'
                catalog.validate(entries)
        with self.assertRaises(GuardError):
            catalog.validate(self.inventory[:-1])
        self.inventory[0]['packages']['pip'] = 'version from /tmp/user'
        with self.assertRaises(GuardError):
            catalog.validate(self.inventory)

    def test_probe_only_uses_empty_memory_and_never_reserves_cards(self):
        for identity, image in catalog.images():
            pod = catalog.probe_spec(sorted(COMPUTE)[0], image)
            self.assertFalse(pod['automountServiceAccountToken'])
            self.assertTrue(pod['securityContext']['runAsNonRoot'])
            self.assertEqual(len(pod['volumes']), 1)
            self.assertEqual(pod['volumes'][0]['emptyDir']['medium'], 'Memory')
            container, = pod['containers']
            self.assertEqual(container['imagePullPolicy'], 'Never')
            self.assertEqual(container['image'], image)
            self.assertTrue(image.endswith('@' + identity['image_digest']))
            self.assertTrue(container['securityContext']['readOnlyRootFilesystem'])
            for resources in container['resources'].values():
                self.assertEqual(resources.keys(), {'cpu', 'memory'})


if __name__ == '__main__':
    unittest.main()

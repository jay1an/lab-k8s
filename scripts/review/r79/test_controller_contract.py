"""Verify the exact release inputs and the worker's real startup check, offline."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations' / 'r79'))
import controller_contract as contract
import controller_release as publisher
import experiment_dav as dav
import worker_package as package
from r71 import versions


class ControllerApproval(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)
        self.revision = 'a' * 40
        self.release = self.state / self.revision
        self.release.mkdir(mode=0o700)
        self.digest = versions.R88_CONTROLLER.digest
        for file in (*contract.FILES, package.WORKER.with_name('controller_contract.py')):
            dest = self.release / file
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            dest.write_bytes((package.ROOT / file).read_bytes())
            dest.chmod(0o600)
        inventory = package.inventory(self.release)
        self.pair = self.revision, package.sha(inventory)
        path = self.release / package.MANIFEST
        path.write_bytes(inventory)
        path.chmod(0o600)
        self.receipt = contract.manifest(lambda f: (self.release / f).read_bytes(), self.digest)
        for obj, key, value in (
            (package, 'CONTROL', package.ROOT),
            (package, 'RELEASES', self.state),
            (package, 'STATE', self.state),
            (dav, 'STATE', self.state),
            (dav, 'ROOT', self.release),
        ):
            self.enterContext(patch.object(obj, key, value))
        self.enterContext(patch.object(publisher, 'pinned_manifest', return_value=self.receipt))

    def test_preflight_is_read_only_and_receipt_is_immutable(self):
        path = contract.receipt_path(self.state, self.digest)
        publisher.reconcile(self.pair, self.digest, 'check')
        self.assertFalse(path.exists())
        with self.assertRaises(FileNotFoundError):
            publisher.reconcile(self.pair, self.digest, 'verify')
        publisher.reconcile(self.pair, self.digest, 'stage')
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        first = path.stat().st_ino
        publisher.reconcile(self.pair, self.digest, 'stage')
        publisher.reconcile(self.pair, self.digest, 'verify')
        self.assertEqual(path.stat().st_ino, first)
        path.write_text('{}')
        with self.assertRaisesRegex(RuntimeError, 'unexpected Runtime approval'):
            publisher.reconcile(self.pair, self.digest, 'stage')
        self.assertEqual(path.read_text(), '{}')
        path.unlink()
        path.symlink_to(self.release / package.MANIFEST)
        with self.assertRaisesRegex(RuntimeError, 'permissions'):
            publisher.reconcile(self.pair, self.digest, 'verify')

    def test_unknown_binary_and_mismatched_inputs_block_release(self):
        for invalid in ('b' * 64, versions.ACCOUNT_CONTROLLER.digest, '../test', ''):
            with self.assertRaisesRegex(RuntimeError, 'unapproved'):
                publisher.reconcile(self.pair, invalid, 'stage')
        self.receipt['files'][str(package.PROJECTS)] = '0' * 64
        with self.assertRaisesRegex(RuntimeError, 'frozen DAV'):
            publisher.reconcile(self.pair, self.digest, 'check')
        (self.release / package.OPTIONS).write_bytes(b'{}')
        with self.assertRaisesRegex(RuntimeError, 'package changed'):
            publisher.reconcile(self.pair, self.digest, 'stage')
        self.assertFalse(contract.receipt_path(self.state, self.digest).exists())

    def test_live_digest_required_even_with_a_healthy_controller(self):
        labels = {dav.LAB + 'binary-sha256': self.digest}
        status = dict(observedGeneration=5, availableReplicas=1, updatedReplicas=1, replicas=1)
        runtime = dict(
            metadata=dict(generation=5),
            status=status,
            spec=dict(template=dict(metadata=dict(annotations=labels))),
        )
        images = [dict(names=[dav.LAYOUT['init']['image']])]

        def get(kind, *_args):
            return runtime if kind == 'deployment' else dict(status=dict(images=images))

        def denied():
            with self.assertRaises(dav.Guard) as guard:
                dav.checked_controller()
            self.assertTrue(guard.exception.retry)

        with patch.object(dav, 'get', side_effect=get):
            denied()
            publisher.reconcile(self.pair, self.digest, 'stage')
            dav.checked_controller()
            labels[dav.LAB + 'binary-sha256'] = versions.R87_CONTROLLER.digest
            denied()
            labels[dav.LAB + 'binary-sha256'] = self.digest
            status['observedGeneration'] = 4
            denied()
            status['observedGeneration'] = 5
            status['replicas'] = 2
            denied()
            status['replicas'] = 1
            images.clear()
            denied()

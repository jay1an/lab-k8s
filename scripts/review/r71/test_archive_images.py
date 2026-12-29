"""Only small synthetic files in private temporary directories."""
from pathlib import Path
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations/r71'))
import archive_images
from archive_images import Image


class ColdImage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.original = b'known test bytes'
        self.image = Image(root / 'test.oci.tar', root / 'off-disk.oci.tar', len(self.original),
                           hashlib.sha256(self.original).hexdigest())
        self.image.path.write_bytes(self.original)
        self.image.path.chmod(0o644)
        capacity = patch('archive_images.shutil.disk_usage')
        capacity.start().return_value.free = 80 << 30
        self.addCleanup(capacity.stop)
        process = patch('archive_images.subprocess.run')
        self.fuser = process.start()
        self.fuser.return_value.returncode = 1
        self.addCleanup(process.stop)

    def test_pinned_gpu_base_matches_workspace_recipe(self):
        versions = Path(__file__).resolve().parents[3] / 'deploy/workspace-images/versions.json'
        image = json.loads(versions.read_text())['series']['cuda-dev']['image']
        key, = [name for name in archive_images.IMAGES if name.endswith('/cuda-dev.oci.tar')]
        self.assertEqual(archive_images.IMAGES[key][1], image['ociArchiveSha256'])
        self.assertEqual(archive_images.LOCATION / Path(key).name, Path(image['ociArchive']))

    def test_inventory_is_cheap_and_both_copies_are_checked_after_restore(self):
        image = self.image
        image.stage()
        image.move()
        with patch.object(archive_images, 'digest', side_effect=AssertionError('large read')):
            self.assertTrue(image.audit(content=False))
        image.restore()
        self.assertFalse(image.audit(content=True))
        image.path.write_bytes(b'x' * image.size)
        shutil.copystat(image.copy, image.path)
        self.assertFalse(image.audit(content=False))
        with self.assertRaisesRegex(RuntimeError, 'local file'):
            image.audit(content=True)

    def test_inventory_rejects_receipt_replaced_with_content(self):
        image = self.image
        image.stage()
        image.move()
        data = b'x' * image.size
        image.copy.write_bytes(data)
        image.receipt.write_text(hashlib.sha256(data).hexdigest() + '\n')
        for verify in (False, True):
            with self.assertRaisesRegex(RuntimeError, 'receipt'):
                image.audit(content=verify)
        with self.assertRaisesRegex(RuntimeError, 'receipt'):
            image.restore()
        self.assertTrue(image.linked())

    def test_wrong_original_cannot_become_an_approved_copy(self):
        image = self.image
        image.path.write_bytes(b'x' * image.size)
        with self.assertRaisesRegex(RuntimeError, 'source digest'):
            image.stage()
        self.assertFalse(image.receipt.exists())
        self.assertFalse(image.path.is_symlink())

    def test_combined_audit_handles_deliberate_restore_and_detects_corruption(self):
        root = self.image.path.parent
        source, storage = root / 'source', root / 'storage'
        source.mkdir()
        storage.mkdir()
        path = source / 'base.tar'
        self.image.path.rename(path)
        with (patch.object(archive_images, 'LAB', root),
              patch.object(archive_images, 'LOCATION', storage),
              patch.object(archive_images, 'IMAGES', {'source/base.tar': (self.image.size, self.image.expected)}),
              patch.object(archive_images, 'check_host')):
            with archive_images.image_lock(readonly=False):
                image = archive_images.image_for('source/base.tar')
                image.stage()
                image.move()
            self.assertEqual(archive_images.audit(content=False), (1, 1, self.image.size))
            image.restore()
            self.assertEqual(archive_images.audit(content=True), (0, 1, self.image.size))
            image.copy.write_bytes(b'x' * image.size)
            with self.assertRaisesRegex(RuntimeError, 'digest'):
                archive_images.audit(content=True)
            self.assertEqual(path.read_bytes(), self.original)

    def test_standalone_mover_excludes_combined_audit(self):
        root = self.image.path.parent
        with patch.object(archive_images, 'LOCATION', root), patch.object(archive_images, 'check_host'):
            with archive_images.image_lock(readonly=False):
                with self.assertRaises(BlockingIOError):
                    archive_images.audit(content=False)
            with archive_images.image_lock(readonly=True), archive_images.image_lock(readonly=True):
                with self.assertRaises(BlockingIOError):
                    with archive_images.image_lock(readonly=False):
                        self.fail('mover joined active readers')

    def test_resume_compares_existing_bytes(self):
        image = self.image
        part = image.copy.with_suffix('.part')
        part.write_bytes(self.original[:5])
        image.stage()
        self.assertEqual(image.copy.read_bytes(), self.original)
        self.assertFalse(part.exists())

    def test_invalid_prefix_leaves_original_untouched(self):
        image = self.image
        part = image.copy.with_suffix('.part')
        part.write_bytes(b'wrong')
        with self.assertRaisesRegex(RuntimeError, 'prefix'):
            image.stage()
        self.assertEqual(image.path.read_bytes(), self.original)
        self.assertEqual(part.read_bytes(), b'wrong')
        self.assertFalse(image.copy.exists())

    def test_stage_move_repeat_verify_and_restore(self):
        image = self.image
        before = image.path.stat()
        image.stage()
        self.assertFalse(image.linked())
        image.stage()
        image.move()
        self.assertTrue(image.linked())
        image.move()
        self.assertEqual(image.path.read_bytes(), self.original)
        image.verify()
        image.restore()
        image.restore()
        self.assertFalse(image.linked())
        self.assertEqual(image.path.read_bytes(), self.original)
        self.assertEqual(image.path.stat().st_mode, before.st_mode)
        self.assertEqual(image.path.stat().st_mtime_ns, before.st_mtime_ns)

    def test_recover_when_copy_completed_before_interruption(self):
        image = self.image
        shutil.copy2(image.path, image.copy)
        image.stage()
        image.verify()
        self.assertFalse(image.linked())

    def test_do_not_adopt_unmatched_file_or_lost_receipt_after_move(self):
        image = self.image
        image.copy.write_bytes(b'x' * image.size)
        shutil.copystat(image.path, image.copy)
        with self.assertRaisesRegex(RuntimeError, 'unconfirmed copy'):
            image.stage()
        self.assertFalse(image.receipt.exists())
        shutil.copy2(image.path, image.copy)
        image.stage()
        image.move()
        image.receipt.unlink()
        with self.assertRaisesRegex(RuntimeError, 'unexpected state'):
            image.stage()
        self.assertFalse(image.receipt.exists())

    def test_stop_if_original_has_changed(self):
        image = self.image
        image.stage()
        image.path.write_bytes(b'a' * image.size)
        with self.assertRaises(RuntimeError):
            image.move()
        self.assertFalse(image.linked())
        self.assertEqual(image.path.read_bytes(), b'a' * image.size)

    def test_in_use_and_incomplete_copies_never_replace_original(self):
        image = self.image
        image.stage()
        self.fuser.return_value.returncode = 0
        with self.assertRaisesRegex(RuntimeError, 'in use'):
            image.move()
        self.fuser.return_value.returncode = 1
        image.copy.write_bytes(b'b' * image.size)
        with self.assertRaisesRegex(RuntimeError, 'digest'):
            image.move()
        self.assertFalse(image.linked())
        self.assertEqual(image.path.read_bytes(), self.original)

    def test_unexpected_symlink_is_refused(self):
        image = self.image
        image.path.rename(image.copy)
        image.path.symlink_to('anything-else')
        with self.assertRaisesRegex(RuntimeError, 'unexpected'):
            image.linked()


if __name__ == '__main__':
    unittest.main()

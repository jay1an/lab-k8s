"""Exercise the selective, authenticated daily restore with synthetic tar streams."""

from datetime import datetime, timedelta
from io import BytesIO
import json
from pathlib import Path
import runpy
import secrets
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import paper_recovery as recovery

ROOT = recovery.PREFIX + '/'
CSV = 'by-year/2026/example/v2/files/数据.csv'


def packed(*extra):
    out = BytesIO()
    with tarfile.open(mode='w:gz', fileobj=out) as archive:
        for name in ('by-year', 'receipts', 'staging', 'locked'):
            item = tarfile.TarInfo(ROOT + name)
            item.type = tarfile.DIRTYPE
            archive.addfile(item)
        files = [
            ('nextcloud-data/private', b'not a paper'),
            (ROOT + 'staging/partial', b'unpublished'),
            (ROOT + CSV, b'1,2\n'),
        ]
        for path, data in files + list(extra):
            item = tarfile.TarInfo(path)
            if isinstance(data, tuple):
                item.type, item.linkname = data
                archive.addfile(item)
            else:
                item.size = len(data)
                archive.addfile(item, BytesIO(data))
    return out.getvalue()


class PaperRecovery(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name).resolve()
        self.target = self.base / 'restored'

    def restore(self, content, valid=True, budget=1024):
        def recover(folder, key, part, metadata, stream):
            self.assertEqual(part, 'files')
            stream.write(content)
            stream.flush()
            self.assertFalse(self.target.exists())
            if not valid:
                raise ValueError('incomplete authentication')

        recovery.restore(None, None, None, recover, self.target, budget)

    def test_only_final_tree_and_no_overwrite(self):
        self.restore(packed(), budget=4)
        files = [p.relative_to(self.target).as_posix() for p in self.target.rglob('*') if p.is_file()]
        self.assertEqual(files, [CSV])
        self.assertEqual((self.target / CSV).read_bytes(), b'1,2\n')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            self.restore(packed())
        self.assertEqual((self.target / CSV).read_bytes(), b'1,2\n')

    def test_daily_uses_only_latest_completed_authenticated_inventory(self):
        daily = runpy.run_path(str(recovery.OPS / 'control02/cloud_daily.py'))
        backup, cloud = daily['b'], daily['cloud']
        temporary = secrets.token_bytes(32)
        config = dict(b=backup, dest=self.base, derive=lambda stamp: temporary)
        now = datetime.now(backup['TZ'])

        def publish(hours, **changes):
            stamp = (now - timedelta(hours=hours)).strftime(backup['STAMP'])
            folder = self.base / stamp
            folder.mkdir()
            info = cloud['save'](folder, temporary, 'files', BytesIO(packed()))
            meta = dict(stamp=stamp, frozen=False, files=info)
            meta.update(changes)
            manifest = folder / 'manifest.aes'
            manifest.write_bytes(backup['encrypt'](temporary, manifest.name, json.dumps(meta).encode()))
            return folder

        # A newer, unfinished day has no manifest and must not hide the
        # latest complete one. A *published* invalid day must fail closed.
        (self.base / now.strftime(backup['STAMP'])).mkdir()
        publish(32)
        with self.assertRaisesRegex(recovery.RecoveryCheck, 'age'):
            recovery.select_daily(config)
        selected = publish(4)
        folder, key, info = recovery.select_daily(config)
        self.assertEqual(folder, selected)
        recovery.restore(folder, key, info, cloud['recover'], self.target, 1024)
        self.assertEqual((self.target / CSV).read_bytes(), b'1,2\n')
        publish(3, frozen=True)
        with self.assertRaisesRegex(recovery.RecoveryCheck, 'expected a daily'):
            recovery.select_daily(config)
        publish(2, files=[0, 'invalid'])
        with self.assertRaisesRegex(recovery.RecoveryCheck, 'files manifest'):
            recovery.select_daily(config)
        publish(1, stamp='wrong day')
        with self.assertRaisesRegex(recovery.RecoveryCheck, 'expected a daily'):
            recovery.select_daily(config)

    def test_no_partial_tree_on_error(self):
        cases = [
            (packed(), False, 4),
            (packed(), True, 3),
            (packed()[:-7], True, 4),
            (packed((ROOT + CSV, b'duplicate')), True, 1024),
            (packed((ROOT + 'receipts/../../../outside', b'escaped')), True, 1024),
            (packed((ROOT + 'by-year/linked', (tarfile.SYMTYPE, '../../outside'))), True, 1024),
            (packed((ROOT + 'by-year/linked', (tarfile.LNKTYPE, ROOT + CSV))), True, 1024),
        ]
        for index, case in enumerate(cases):
            with self.subTest(case=index):
                with self.assertRaises((ValueError, EOFError)):
                    self.restore(*case)
                self.assertEqual(list(self.base.iterdir()), [])

    def test_missing_or_mismatched_live_receipts_rejected(self):
        class VerifiedCopy:
            def verify_archive(self):
                return dict(ok=True, checked=1)

        def store(queue, root):
            self.assertEqual((queue, root), ('', self.target))
            return VerifiedCopy()

        self.restore(packed((ROOT + 'receipts/demo/v1.json', b'{}')))
        live = self.base / 'live'
        receipts = live / 'receipts/demo'
        receipts.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, 'every current receipt'):
            recovery.verify(self.target, live, store)
        (receipts / 'v1.json').write_bytes(b'different')
        with self.assertRaisesRegex(ValueError, 'receipt differs'):
            recovery.verify(self.target, live, store)


if __name__ == '__main__':
    unittest.main()

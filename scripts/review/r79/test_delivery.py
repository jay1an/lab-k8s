"""Operator delivery is idempotent, tamper-evident and preserves unrelated jobs."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations' / 'r79'))
import consumer
import worker_package as package


class QueueDelivery(unittest.TestCase):
    a = ('1' * 40, 'a' * 64)
    b = ('2' * 40, 'b' * 64)

    def test_preserves_other_lines_and_replaces_only_own_release(self):
        base = b'LANG=C.UTF-8\n* * * * * /usr/bin/true # other\n'
        one = consumer.update(base, self.a)
        self.assertEqual(consumer.installed(one), self.a)
        self.assertEqual(consumer.update(one, self.a), one)
        after = b'# another comment\n'
        two = consumer.update(one + after, self.b)
        self.assertEqual(two, base + consumer.entry(*self.b) + after)
        self.assertEqual(consumer.update(two, None), base + after)
        self.assertFalse(consumer.update(b'', None))

    def test_aborts_on_duplicate_or_changed_entry(self):
        entry = consumer.entry(*self.a)
        cases = (
            entry + entry,
            entry.replace(b' -IBu ', b' -u '),
            entry[:-1],
            b'# local\n' + consumer.TAG + b'\n',
        )
        for source in cases:
            with self.assertRaises(RuntimeError):
                consumer.update(source, self.a)
        with self.assertRaises(RuntimeError):
            consumer.entry('../wrong', 'a' * 64)

    def test_package_rejects_an_added_import_or_symbolic_link(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            (folder / 'ok').touch(mode=0o600)
            digest = package.inventory(folder)
            other = folder / 'shadow.py'
            other.touch(mode=0o600)
            self.assertNotEqual(digest, package.inventory(folder))
            (folder / 'link').symlink_to(other)
            with self.assertRaises(RuntimeError):
                package.inventory(folder)

    def test_service_health_expiry_and_wrong_version(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(consumer, 'STATE', Path(tmp)),
            patch.object(consumer, 'HEARTBEAT', Path(tmp) / 'status'),
            patch.object(consumer.time, 'time') as clock,
        ):
            clock.return_value = 10000
            consumer.write_status(self.a[0], 'complete', claims=0, deferred=0)
            self.assertEqual(consumer.status(self.a[0]), 'complete')
            with self.assertRaises(RuntimeError):
                consumer.status(self.b[0])
            clock.return_value += 200
            with self.assertRaises(RuntimeError):
                consumer.status(self.a[0])
            consumer.write_status(self.a[0], 'failed')
            with self.assertRaises(RuntimeError):
                consumer.status(self.a[0])

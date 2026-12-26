"""Release retirement never needs a cluster or a service executable in tests."""

from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import release_cache as cache
from release_bundle import Release, sha


class ReleaseCache(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(cache, 'TARGET', directory))
        self.enterContext(patch.object(cache, 'ARCHIVE', directory / 'store'))
        (directory / 'r71').mkdir()
        self.now = datetime.now(timezone.utc)
        self.cutoff = self.now - cache.GRACE
        self.app = 'lab-runtime'
        self.ns = cache.SERVICES[self.app]
        data = b'\x7fELF\x02\x01' + bytes(12) + b'>\0' + os.urandom(800000)
        self.bundle = Release(self.ns, self.app, data, sha(data))
        self.parts = {0, 1}
        self.documents = {}
        for i in self.parts:
            doc = self.bundle.config_map(i)
            m = doc['metadata']
            m.update(
                uid='uid-' + str(i),
                resourceVersion=str(80 + i),
                creationTimestamp=(self.now - timedelta(days=3)).isoformat(),
            )
            self.documents[m['name']] = doc
        self.deployment = dict(
            kind='Deployment',
            metadata=dict(name=self.app, namespace=self.ns, generation=15),
            spec=dict(replicas=1, template={'release-parts': 'lab-runtime-11223344556677-00'}),
            status=dict(observedGeneration=15, replicas=1, updatedReplicas=1, availableReplicas=1),
        )
        self.workloads = [self.deployment]
        self.deletes = []
        self.enterContext(patch.object(cache, 'k', side_effect=self.api))
        self.enterContext(patch('release_bundle.k', side_effect=AssertionError('unexpected live request')))

    def api(self, *args, obj=None):
        if args[:2] == ('get', cache.WORKLOADS):
            return json.dumps(dict(metadata={}, items=self.workloads))
        if args[:2] == ('get', 'configmap'):
            return json.dumps(self.documents[args[2]])
        self.assertEqual(args[0], 'delete')
        name, _, query = args[1].rpartition('/')[2].partition('?')
        meta = self.documents[name]['metadata']
        self.assertEqual(obj['preconditions'], {k: meta[k] for k in ('uid', 'resourceVersion')})
        self.deletes.append(name)
        if not query:
            self.assertNotIn('dryRun', obj)
            self.assertTrue(cache.archive_path(self.bundle).exists())
            del self.documents[name]
        else:
            self.assertEqual(query, 'dryRun=All')
            self.assertEqual(obj['dryRun'], ['All'])
        return json.dumps(dict(status='Success', details=dict(name=name, uid=meta['uid'])))

    def evict(self, apply=True):
        return cache.evict(self.bundle, self.parts, self.cutoff, apply=apply)

    def test_archive_and_restore_every_byte_before_applying(self):
        self.assertGreater(self.evict(False), 0)
        self.assertEqual(len(self.documents), 2)
        self.assertFalse(cache.ARCHIVE.exists())
        self.assertEqual(self.evict(), sum(map(len, self.bundle.parts)))
        self.assertEqual(len(self.documents), 0)
        recovered = cache.restore_bundle(cache.archive_path(self.bundle).name)
        self.assertEqual(recovered.parts, self.bundle.parts)
        self.assertEqual(recovered.digest, self.bundle.digest)

    def test_rollback_or_new_reference_blocks_the_entire_group(self):
        for kind in ('ReplicaSet', 'CronJob', 'Pod'):
            with self.subTest(kind=kind):
                self.workloads[1:] = [
                    dict(
                        kind=kind,
                        metadata=dict(namespace=self.ns),
                        spec=dict(replicas=0, envFrom=[{'name': self.bundle.key + '-01'}]),
                    )
                ]
                with self.assertRaisesRegex(RuntimeError, 'became active'):
                    self.evict()
                self.assertFalse(self.deletes)

    def test_only_stable_deployment(self):
        self.deployment['status']['observedGeneration'] -= 1
        with self.assertRaisesRegex(RuntimeError, 'not stable'):
            self.evict()
        self.assertFalse(self.deletes)

    def test_one_modified_part_or_annotation_protects_all(self):
        doc = self.documents[self.bundle.key + '-01']
        for section, changes in [
            (doc, {'immutable': False}),
            (doc['metadata'], {'labels': {}}),
            (doc['metadata'], {'finalizers': ['other']}),
            (doc, {'binaryData': {'chunk-01': 'YWJj'}}),
        ]:
            with patch.dict(section, changes), self.assertRaises(RuntimeError):
                self.evict()
        self.assertFalse(self.deletes)
        self.assertFalse(cache.ARCHIVE.exists())

    def test_recent_group_is_retained(self):
        self.documents[self.bundle.key + '-01']['metadata']['creationTimestamp'] = self.now.isoformat()
        self.assertEqual(self.evict(), 0)
        self.assertFalse(self.deletes)

    def test_interruption_needs_a_verified_archive(self):
        self.parts = {1}
        with self.assertRaisesRegex(RuntimeError, 'partial'):
            self.evict()
        cache.preserve(self.bundle)
        path = cache.archive_path(self.bundle)
        content = path.read_bytes()
        path.write_bytes(content[:-3])
        with self.assertRaises((EOFError, OSError, RuntimeError)):
            self.evict()
        self.assertFalse(self.deletes)
        path.write_bytes(content)
        self.assertEqual(self.evict(), len(self.bundle.parts[1]))
        self.assertEqual(self.deletes, [self.bundle.key + '-01'])

    def test_unrelated_file_cannot_be_restored(self):
        for bad in ('../' + cache.archive_path(self.bundle).name, 'lab-portal-aa.gz', 'lab-policy.gz'):
            with self.assertRaises(RuntimeError):
                cache.restore_bundle(bad)


if __name__ == '__main__':
    unittest.main()

"""Release retirement never needs a cluster or a service executable in tests."""

from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import gzip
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
        self.check_volume = self.enterContext(patch.object(cache.archive_disk, 'check_volume'))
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

    def test_offline_disk_missing_cannot_create_directory_or_remove_parts(self):
        self.check_volume.side_effect = RuntimeError('disk unavailable')
        with self.assertRaisesRegex(RuntimeError, 'disk unavailable'):
            self.evict()
        self.assertFalse(cache.ARCHIVE.exists())
        self.assertFalse(self.deletes)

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

    def test_zero_replica_history_is_counted_once_and_remains_protected(self):
        active = self.app + '-11223344556677'
        old = self.bundle.key
        history = dict(
            kind='ReplicaSet',
            metadata=dict(namespace=self.ns),
            spec=dict(replicas=0, volumes=[old + '-00', old + '-01', active + '-00']),
        )
        self.workloads.extend([history, history])
        refs = cache.references(self.app)
        self.assertEqual(refs.workloads, {active})
        self.assertEqual(refs.scaled_down_only, {old})
        self.assertEqual(refs.protected, {active, old})
        detail = refs.describe({active: {0}, old: self.parts})
        self.assertIn('0.75 MiB', detail)
        self.assertIn('1.5 MiB', detail)
        self.assertNotIn(old, detail)
        with patch.object(cache, 'inventory', return_value={active: {0}, old: self.parts}):
            cache.cleanup(self.app, apply=True)
        self.assertFalse(self.deletes)
        self.assertFalse(cache.ARCHIVE.exists())
        history['status'] = {'replicas': 1}
        refs = cache.references(self.app)
        self.assertFalse(refs.scaled_down_only)
        self.assertEqual(refs.protected, {active, old})

    def test_history_cannot_supply_missing_deployment_identity(self):
        self.deployment['spec']['template']['release-parts'] = 'absent'
        self.workloads.append(dict(kind='Pod', metadata=dict(namespace=self.ns), spec={'name':self.bundle.key}))
        with self.assertRaisesRegex(RuntimeError, 'missing active release'):
            cache.references(self.app)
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
        with redirect_stdout(io.StringIO()) as log:
            self.assertIsNone(cache.candidate(self.app, self.bundle.key, self.parts, self.cutoff))
            self.assertEqual(self.evict(), 0)
        when = (self.now + cache.GRACE).astimezone(timezone(timedelta(hours=8))).isoformat()
        self.assertEqual(log.getvalue().count(when), 2)
        self.assertEqual(log.getvalue().count(self.bundle.key + '-01'), 2)
        self.assertFalse(self.deletes)

    def test_previously_archived_group_still_checks_age_and_timezone(self):
        cache.preserve(self.bundle)
        meta = self.documents[self.bundle.key + '-00']['metadata']
        meta['creationTimestamp'] = self.now.isoformat()
        with redirect_stdout(io.StringIO()) as log:
            self.assertEqual(self.evict(), 0)
        self.assertIn('最早复查时间', log.getvalue())
        meta['creationTimestamp'] = self.now.replace(tzinfo=None).isoformat()
        with self.assertRaisesRegex(RuntimeError, 'timezone'):
            self.evict()
        self.assertFalse(self.deletes)
        meta['creationTimestamp'] = self.cutoff.isoformat()
        self.assertGreater(self.evict(apply=False), 0)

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

    def test_recovery_uses_original_bytes_independent_of_compressor(self):
        self.evict()
        path = cache.archive_path(self.bundle)
        before = path.read_bytes()
        with patch('gzip.compress', side_effect=AssertionError('unexpected repack')):
            recovered = cache.restore_bundle(path.name)
        self.assertEqual(b''.join(recovered.parts), before)
        self.assertEqual(recovered.config_map(0), self.bundle.config_map(0))
        self.assertEqual(recovered.packed, self.bundle.packed)
        self.assertEqual(recovered.digest, self.bundle.digest)

    def test_other_compressed_representation_still_needs_its_own_identity(self):
        self.evict()
        path = cache.archive_path(self.bundle)
        data = gzip.decompress(path.read_bytes())
        packed = gzip.compress(data, mtime=1)
        path.write_bytes(packed)
        with self.assertRaisesRegex(RuntimeError, 'drift'):
            cache.restore_bundle(path.name)
        alternate = path.with_name(f'{self.app}-{sha(packed)[:14]}-{sha(data)}.gz')
        path.rename(alternate)
        self.assertEqual(b''.join(cache.restore_bundle(alternate.name).parts), packed)

    def test_original_archive_must_be_single_member_bounded_and_integral(self):
        self.evict()
        path = cache.archive_path(self.bundle)
        packed = path.read_bytes()
        data = gzip.decompress(packed)
        for changed in (
            packed[:-2],
            packed + b'trailing',
            packed + gzip.compress(b''),
            gzip.compress(b'wrong'),
        ):
            with self.subTest(size=len(changed)):
                alternate = path.with_name(f'{self.app}-{sha(changed)[:14]}-{sha(data)}.gz')
                alternate.write_bytes(changed)
                with self.assertRaises(RuntimeError):
                    cache.restore_bundle(alternate.name)
        with patch('release_bundle.MAX_EXECUTABLE', 1024):
            with self.assertRaisesRegex(RuntimeError, 'too large'):
                cache.restore_bundle(path.name)

    def run_cleanup(self, apply=True):
        with patch.object(cache, 'inventory', return_value={self.bundle.key: self.parts}):
            cache.cleanup(self.app, apply=apply)

    def local_binary(self):
        folder = cache.TARGET / 'r58'
        folder.mkdir(exist_ok=True)
        path = folder / (self.app + '-123456789abc')
        path.write_bytes(gzip.decompress(b''.join(self.bundle.parts)))
        return path

    def test_exact_selection_cannot_grow_after_preview(self):
        self.local_binary()
        with patch.object(cache, 'inventory', return_value={
            self.bundle.key: self.parts, 'lab-runtime-aaaaaaaaaaaaaa': {0},
        }):
            # No data exists for the second group. Even reading its first part is a test failure.
            cache.cleanup(self.app, apply=False, only=[self.bundle.key])
            self.assertEqual(len(self.documents), 2)
            self.assertFalse(cache.ARCHIVE.exists())
            cache.cleanup(self.app, apply=True, only=[self.bundle.key, self.bundle.key])
            self.assertFalse(self.documents)
            self.assertEqual(cache.restore_bundle(cache.archive_path(self.bundle).name).parts, self.bundle.parts)

    def test_selection_is_checked_before_the_first_write(self):
        self.local_binary()
        active = 'lab-runtime-11223344556677'
        for selection in [[], [self.bundle.key, active], [self.bundle.key, 'missing'],
                          ['lab-runtime-*'], [self.bundle.key + '-00']]:
            with self.subTest(selection=selection), patch.object(
                cache, 'inventory', return_value={self.bundle.key: self.parts, active: {0}},
            ):
                with self.assertRaisesRegex(RuntimeError, 'selected release'):
                    cache.cleanup(self.app, apply=True, only=selection)
                self.assertFalse(self.deletes)
                self.assertFalse(cache.ARCHIVE.exists())

    def test_selection_does_not_override_the_grace_period(self):
        self.local_binary()
        cache.preserve(self.bundle)
        newest = self.bundle.config_map(1)['metadata']['name']
        self.documents[newest]['metadata']['creationTimestamp'] = self.now.isoformat()
        with patch.object(cache, 'inventory', return_value={self.bundle.key: self.parts}):
            cache.cleanup(self.app, apply=True, only=[self.bundle.key])
        self.assertFalse(self.deletes)
        self.assertEqual(len(self.documents), 2)

    def test_cleanup_matches_local_executable_even_if_compressor_changes(self):
        self.local_binary()
        with patch('gzip.compress', side_effect=AssertionError('unexpected repack')):
            self.run_cleanup(False)
            self.assertEqual(len(self.documents), 2)
            self.assertFalse(cache.ARCHIVE.exists())
            self.run_cleanup()
            self.assertFalse(self.documents)
            self.assertEqual(
                cache.restore_bundle(cache.archive_path(self.bundle).name).parts, self.bundle.parts
            )

    def test_no_matching_build_or_untrusted_link_preserves_every_part(self):
        path = self.local_binary()
        saved = path.read_bytes()
        path.write_bytes(saved[:-5] + b'wrong')
        self.run_cleanup()
        path.unlink()
        other = path.with_name('wrong-name')
        other.write_bytes(saved)
        path.symlink_to(other)
        self.run_cleanup()
        self.assertFalse(self.deletes)
        self.assertFalse(cache.ARCHIVE.exists())

    def test_partial_cleanup_uses_verified_previous_archive(self):
        self.local_binary()
        self.parts = {1}
        with self.assertRaisesRegex(RuntimeError, 'partial'):
            self.run_cleanup()
        self.assertFalse(self.deletes)
        cache.preserve(self.bundle)
        self.run_cleanup()
        self.assertEqual(self.deletes, [self.bundle.key + '-01'])

    def test_archive_audit_does_not_need_cluster_or_deployment_files(self):
        cache.preserve(self.bundle)
        original = cache.archive_path(self.bundle)
        before = original.read_bytes()
        with patch.object(cache, 'k', side_effect=AssertionError('no cluster access')):
            self.assertEqual(cache.audit(), {self.app: 1})
            self.assertEqual(original.read_bytes(), before)
        with self.assertRaisesRegex(RuntimeError, 'validation'):
            original.write_bytes(before[:-2])
            cache.audit()

    def test_archive_directory_must_be_private(self):
        cache.preserve(self.bundle)
        cache.ARCHIVE.chmod(0o755)
        with self.assertRaisesRegex(RuntimeError, 'private'):
            cache.audit()

    def test_unrelated_file_cannot_be_restored(self):
        for bad in ('../' + cache.archive_path(self.bundle).name, 'lab-portal-aa.gz', 'lab-policy.gz'):
            with self.assertRaises(RuntimeError):
                cache.restore_bundle(bad)


if __name__ == '__main__':
    unittest.main()

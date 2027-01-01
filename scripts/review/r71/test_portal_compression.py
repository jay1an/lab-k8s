"""Offline fixtures for mixed delivery, immutable archives and rollback."""
import base64
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / 'operations'), str(HERE)]
from lab_health import cluster
import portal_assets as portal
import portal_compress as migration
import portal_encoding as encoding
import portal_retention as storage
from portal_mounts import ENTRY, ASSETS, PREFIX, SERVER_MAP, SERVER, Layout, compose, layout
from release_inventory import Inventory, MIB
from test_portal import legacy, FIRST, SECOND, PAST, OLD, HISTORY, NEW, CSS, JS, NEXT, SECTION, flat


def saved(label, data):
    return {'metadata': {'name': label, 'namespace': portal.NS, 'uid': 'uid', 'resourceVersion': 'rv',
                         'creationTimestamp': '2026-01-01T00:00:00Z'},
            'immutable': True, **encoding.encode(label, data)}


class Encoding(unittest.TestCase):
    def test_both_representations_recover_original_utf8(self):
        for source in (OLD, PREFIX + OLD):
            data = {**flat(FIRST), JS: '原始脚本\n'}
            doc = saved(source, data)
            self.assertEqual(encoding.decode(doc, portal.NS, source), data)
            self.assertEqual(doc['data']['index.html'], 'first')
            self.assertEqual('binaryData' in doc, source.startswith(PREFIX))
            if source.startswith(PREFIX):
                self.assertEqual(gzip.decompress(base64.b64decode(doc['binaryData'][JS])).decode(), data[JS])

    def test_decompression_rejects_trailing_data_truncation_and_excess(self):
        part = gzip.compress(b'abc')
        for payload in (part + b'x', part[:-1], b'bad', part * 2, gzip.compress(b'x' * 100)):
            with self.assertRaises(RuntimeError):
                encoding.decode_one(payload, 8)

    def test_behind_gateway_only_public_assets_enable_proxied_gzip(self):
        site = encoding.server()['nginx.conf']
        self.assertEqual(site.count('gzip_proxied any;'), 1)
        block = site.split('location ~ ^/lab/assets/ {')[1].split('\n    }')[0]
        for directive in ('gzip_proxied any;', 'gzip_static always;', 'gunzip on;', 'gzip_vary on;'):
            self.assertIn(directive, block)

    def test_control_objects_and_packed_empty_release(self):
        label = PREFIX + OLD
        entries = {k: flat(FIRST)[k] for k in ENTRY}
        doc = saved(label, entries)
        self.assertNotIn('binaryData', doc)
        self.assertEqual(encoding.decode(doc, portal.NS, label), entries)
        doc['immutable'] = False
        with self.assertRaises(RuntimeError):
            encoding.decode(doc, portal.NS, label)
        with self.assertRaises(RuntimeError):
            encoding.decode(saved(SERVER_MAP, {'nginx.conf': 'other'}), portal.NS, SERVER_MAP)

    def test_headroom_includes_both_formats(self):
        inv = Inventory({}, frozenset({OLD, PREFIX + OLD, SERVER_MAP}))
        self.assertEqual(inv.upper_bound, 3 * MIB)
        self.assertEqual(inv.growth(PREFIX + OLD, 1), 0)
        self.assertEqual(inv.growth(PREFIX + NEW, 1), MIB)
        with patch.object(storage, 'inspect', return_value=inv), patch('release_inventory.LIMIT_MIB', 3):
            with self.assertRaises(RuntimeError):
                storage.reserve({PREFIX + OLD, PREFIX + NEW})


class Delivery(unittest.TestCase):
    def setUp(self):
        self.bundles = {OLD: flat(FIRST), HISTORY: flat(PAST), NEW: flat(SECOND)}
        self.plan = Layout(NEW, {CSS: HISTORY, JS: OLD, NEXT: NEW, SECTION: NEW})

    def test_future_release_cannot_trigger_retirement_or_another_migration(self):
        start = compose(legacy(), NEW, self.plan.assets)
        with patch.object(storage, 'workloads', return_value=({'spec': {'template': start}}, [])), \
                patch.object(portal, 'template', return_value=start), patch.object(storage, 'raw_releases') as read:
            for action in (migration.migrate, lambda **kw: storage.retire(migration.ENTRIES, **kw)):
                with self.assertRaisesRegex(RuntimeError, 'unexpected portal baseline'):
                    action(apply=True)
            read.assert_not_called()

    def test_only_pinned_upgrade_can_retire_a_verified_deferred_original(self):
        final = compose(legacy(), NEW, self.plan.assets, compressed=self.plan.releases)
        original = self.bundles[OLD]
        compressed = migration.packed(self.plan, self.bundles)
        budget = Inventory({}, frozenset({OLD, PREFIX + NEW}))
        with (
            patch.object(storage, 'workloads', return_value=({'spec': {'template': final}}, [])),
            patch.object(storage, 'inspect', return_value=budget),
            patch.object(storage, 'live', return_value=compressed),
            patch.object(storage, 'load', side_effect={OLD: original}.__getitem__),
            patch.object(storage, 'k', return_value=json.dumps(saved(OLD, original))),
            patch.object(portal, 'verify_files') as verify,
            patch.object(storage, 'remove_configmap') as delete,
            redirect_stdout(io.StringIO()),
        ):
            with self.assertRaisesRegex(RuntimeError, 'unexpected portal baseline'):
                storage.retire((HISTORY, OLD), apply=True, successor=HISTORY)
            delete.assert_not_called()
            storage.retire((HISTORY, OLD), apply=False, successor=NEW)
            verify.assert_called_once_with(layout(final), compressed)
            delete.assert_called_once_with(
                portal.NS, OLD, {'uid': 'uid', 'resourceVersion': 'rv'}, dry=True,
            )

    def test_deferred_original_must_agree_with_live_catalog(self):
        plan = Layout(NEW, self.plan.assets, self.plan.releases)
        compressed = migration.packed(plan, self.bundles)
        budget = Inventory({}, frozenset({OLD}))
        with (
            patch.object(storage, 'inspect', return_value=budget),
            patch.object(storage, 'load', return_value={**self.bundles[OLD], JS: 'drift'}),
            self.assertRaisesRegex(RuntimeError, 'portal file drift'),
        ):
            storage.remaining_originals(plan, compressed)

    def test_latest_consumer_owns_sequence_and_duplicate_bytes_are_dropped(self):
        compact = migration.packed(self.plan, self.bundles)
        self.assertNotIn(CSS, compact[NEW])
        self.assertNotIn(CSS, compact[OLD])
        self.assertIn(CSS, compact[HISTORY])
        plans = migration.stages(self.plan, compact, entries=(OLD, NEW))
        self.assertEqual([p.compressed for p in plans], [{OLD}, {OLD, NEW, HISTORY}])
        start = compose(legacy(), NEW, self.plan.assets)
        mixed = compose(start, NEW, self.plan.assets, compressed={OLD})
        final = compose(mixed, NEW, self.plan.assets, compressed=self.plan.releases)
        self.assertEqual(layout(mixed), plans[0])
        self.assertEqual(layout(final), plans[-1])
        self.assertEqual(compose(final, NEW, self.plan.assets), final)
        self.assertEqual(compose(final, NEW, self.plan.assets, compressed=set()), start)
        with self.assertRaises(ValueError):
            compose(mixed, OLD, self.plan.assets)

    def test_health_sees_stalled_delivery_without_loading_configmaps(self):
        def healthy(template):
            kube = Mock()
            kube.get.side_effect = [cluster.CURRENT.controller.digest + '\ttrue\ttrue',
                                    cluster.CURRENT.api.digest + '\ttrue\ttrue\ttrue\t' + cluster.CATALOG,
                                    json.dumps(template)]
            with patch.object(cluster, 'PORTAL', NEW):
                version, flags = cluster.releases(kube)
            self.assertEqual(flags.status, 'ok')
            self.assertEqual([call.args[0] for call in kube.get.call_args_list], ['deployment'] * 3)
            return version.status == 'ok'

        original = compose(legacy(), NEW, self.plan.assets)
        partial = compose(original, NEW, self.plan.assets, compressed={OLD})
        final = compose(original, NEW, self.plan.assets, compressed=self.plan.releases)
        self.assertTrue(healthy(original))
        self.assertFalse(healthy(partial))
        self.assertTrue(healthy(final))
        final['spec']['volumes'][-1]['configMap']['name'] = 'unexpected'
        self.assertFalse(healthy(final))

    def test_tampered_mount_or_missing_nginx_is_invalid(self):
        plan = compose(legacy(), NEW, self.plan.assets, compressed=self.plan.releases)
        for failure in ('alias', 'configuration', 'entry', 'mismatch'):
            spec = deepcopy(plan)
            volumes = {v['name']: v for v in spec['spec']['volumes']}
            if failure == 'configuration':
                volumes[SERVER]['configMap']['name'] = 'unknown'
            elif failure == 'entry':
                volumes[NEW]['configMap']['name'] = NEW
            else:
                source = volumes[ASSETS]['projected']['sources'][0]['configMap']
                source['items'][0]['path'] = source['items'][0]['key'] + ('.gz.gz' if failure == 'alias' else '')
            with self.assertRaises(ValueError):
                layout(spec)

    def test_next_release_and_rollback_keep_compression_and_old_tabs(self):
        before = layout(legacy())
        active = compose(legacy(), OLD, before.assets, compressed=before.releases)
        archives = {PREFIX + label: bundle for label, bundle in self.bundles.items() if label != NEW}
        deployments = []

        def switch(ns, name, current, after, check, dry=False):
            nonlocal active
            if not dry:
                self.assertEqual(active, current)
                active = after
                deployments.append(layout(active))
                check()

        def read(name, data=None, *, dry=False):
            if name == SERVER_MAP:
                return encoding.server()
            self.assertTrue(name.startswith(PREFIX))
            if data is not None and not dry:
                archives[name] = data
            return archives.get(name, data)

        with (patch.object(portal, 'template', side_effect=lambda: active),
              patch.object(portal, 'deploy', side_effect=switch), patch.object(portal, 'archive', side_effect=read),
              patch.object(portal, 'build', return_value=SECOND), patch.object(portal, 'verify_files'),
              redirect_stdout(io.StringIO())):
            for action in ('--check', '--release', '--verify', '--check-rollback', '--rollback'):
                portal.publish(None, '', '', 'r71', OLD, lambda: None, action)
        self.assertEqual([plan.active for plan in deployments], [OLD, NEW, OLD])
        self.assertTrue(all(plan.compressed == plan.releases for plan in deployments))
        self.assertEqual(layout(active).assets, self.plan.assets)
        self.assertEqual(set(archives[PREFIX + NEW]), {*ENTRY, NEXT, SECTION})

    def test_offline_rollback_and_tamper(self):
        with (tempfile.TemporaryDirectory() as temp, patch.object(storage.archive_disk, 'check_volume'),
              patch.object(storage.archive_disk, 'check_private'), patch.object(storage, 'ARCHIVE', Path(temp))):
            storage.preserve(OLD, self.bundles[OLD])
            storage.preserve(OLD, self.bundles[OLD])
            self.assertEqual(storage.load(OLD), self.bundles[OLD])
            path, = Path(temp).iterdir()
            path.write_bytes(path.read_bytes()[:-1])
            with self.assertRaises(RuntimeError):
                storage.load(OLD)

    def test_zero_replicas_and_future_job_still_protect_exact_objects(self):
        holders = [{'kind': 'ReplicaSet', 'spec': {'replicas': 0, 'mount': OLD}},
                   {'kind': 'CronJob', 'spec': {'configMapRef': {'name': HISTORY}}},
                   {'kind': 'Pod', 'spec': {'configMapRef': {'name': PREFIX + NEW}}}]
        protected = storage.references(holders)
        self.assertEqual(protected, {OLD, HISTORY})
        plan = self.plan.switch(NEW, self.plan.assets)
        full = Layout(plan.active, plan.assets, plan.releases)
        budget = Inventory({}, frozenset(plan.releases))
        with (patch.object(storage, 'inspect', return_value=budget),
              patch.object(storage, 'k', return_value=json.dumps(saved(NEW, flat(SECOND)))) as get,
              patch.object(storage, 'load', return_value=flat(SECOND))):
            selected = storage.eligible(full, self.bundles, protected, datetime(2026, 2, 1, tzinfo=timezone.utc))
            self.assertEqual(selected, {NEW: {'uid': 'uid', 'resourceVersion': 'rv'}})
            get.assert_called_once()

    def test_drift_before_delete_stops_retirement(self):
        previous = {'metadata': {'uid': 'a', 'generation': 123}, 'spec': {}}
        for field, new in [('uid', 'b'), ('generation', 124)]:
            current = deepcopy(previous)
            current['metadata'][field] = new
            with patch.object(storage, 'workloads', return_value=(current, [])), self.assertRaises(RuntimeError):
                storage.unchanged(previous)


if __name__ == '__main__':
    unittest.main()

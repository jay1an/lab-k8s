"""Exercise asset publication with in-memory objects and no live cluster."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import portal_assets as portal
from portal_mounts import ENTRY, ROOT, Layout, compose, layout

JS = 'index-1234abcd.js'
CSS = 'style-abcdef01.css'
NEXT = 'index-1234abce.js'
SECTION = 'management--4cc41b1.js'


def build(html, assets):
    files = {'index.html': html, **{'assets/' + name: value for name, value in assets.items()}}
    files['build-metadata.json'] = json.dumps({'files': [
        {'path': path, 'bytes': len(value.encode()), 'sha256': portal.sha(value.encode())}
        for path, value in files.items()
    ]})
    return files


def label(series, files):
    return 'portal-' + series + '-' + portal.sha(files['build-metadata.json'].encode())[:12]


def flat(files):
    return {Path(key).name: value for key, value in files.items()}


FIRST = build('first', {JS: 'original', CSS: 'style'})
PAST = build('past', {CSS: 'style'})
SECOND = build('second', {NEXT: 'app', SECTION: 'management', CSS: 'style'})
OLD = label('r69', FIRST)
HISTORY = label('r68', PAST)
NEW = label('r71', SECOND)


def mounted(name, key, prefix=''):
    return dict(name=name, readOnly=True, subPath=key, mountPath=ROOT + prefix + key)


def legacy():
    mounts = [mounted('portal-identity', 'identity-config.json'), *(mounted(OLD, page) for page in ENTRY),
              mounted(OLD, JS, 'assets/'), mounted(HISTORY, CSS, 'assets/')]
    volumes = [dict(name=source, configMap=dict(name=source)) for source in ('portal-identity', OLD, HISTORY)]
    container = dict(name='portal', image=portal.IMAGE, volumeMounts=mounts)
    return dict(spec=dict(containers=[container], volumes=volumes, automountServiceAccountToken=False))


class Mounts(unittest.TestCase):
    def test_projection_is_idempotent_and_preserves_old_tabs(self):
        old = legacy()
        start = layout(old)
        self.assertEqual(start, Layout(OLD, {JS: OLD, CSS: HISTORY}))
        files = {**start.assets, SECTION: NEW, NEXT: NEW}
        stage = compose(old, OLD, files)
        end = compose(stage, NEW, files)
        self.assertEqual(layout(stage), Layout(OLD, files))
        self.assertEqual(layout(end), Layout(NEW, files))
        self.assertEqual(compose(end, OLD, files), stage)
        self.assertEqual(compose(end, NEW, files), end)
        self.assertEqual(old, legacy())

    def test_unexpected_alias_or_writable_web_mount(self):
        for change in [dict(readOnly=False), dict(subPath='index.html'),
                       dict(mountPath=ROOT + 'assets/../identity-config.json')]:
            old = legacy()
            old['spec']['containers'][0]['volumeMounts'][-1].update(change)
            with self.assertRaises(ValueError):
                layout(old)

    def test_cached_files_cannot_be_removed_or_replaced(self):
        old = legacy()
        for files in ({JS: OLD}, {JS: NEW, CSS: HISTORY}, {JS: OLD, CSS: HISTORY, 'source.js.map': NEW}):
            with self.assertRaises(ValueError):
                compose(old, NEW, files)


class Switch(unittest.TestCase):
    def setUp(self):
        self.active = legacy()
        self.read_archive = portal.archive
        self.archives = {HISTORY: flat(PAST), OLD: flat(FIRST)}
        self.files = SECOND.copy()
        self.deployments = []
        for name, callback in dict(template=lambda: deepcopy(self.active), build=lambda *args: self.files,
                                   archive=self.archive, verify_files=self.served, deploy=self.deploy).items():
            mock = patch.object(portal, name, callback)
            mock.start()
            self.addCleanup(mock.stop)

    def archive(self, name, data=None, *, dry=False):
        if data is not None and not dry:
            self.archives[name] = data
        return self.archives.get(name, data)

    def served(self, expected, bundles):
        self.assertEqual(layout(self.active), expected)
        self.assertEqual(self.archives[expected.active], bundles[expected.active])
        for file, source in expected.assets.items():
            self.assertEqual(self.archives[source][file], bundles[source][file])

    def deploy(self, namespace, name, before, after, check, dry=False):
        self.assertEqual(before, self.active)
        if dry:
            return
        self.active = after
        self.deployments.append(layout(after).active)
        try:
            check()
        except Exception:
            self.active = before
            raise

    def run_mode(self, mode, verify=lambda: None):
        portal.publish(None, '', '', 'r71', OLD, verify, '--' + mode)

    def test_stage_forward_and_reverse(self):
        self.run_mode('check')
        self.assertNotIn(NEW, self.archives)
        self.run_mode('release')
        self.run_mode('verify')
        self.run_mode('check-rollback')
        self.assertEqual(self.deployments, [OLD, NEW])
        self.run_mode('rollback')
        self.assertEqual(self.deployments, [OLD, NEW, OLD])
        self.assertEqual(layout(self.active).assets, {CSS: HISTORY, JS: OLD, NEXT: NEW, SECTION: NEW})

    def test_second_compact_release_reuses_chunks_and_rolls_back(self):
        self.run_mode('release')
        entry = 'index-abcdabcd.js'
        self.files = build('third', {entry: 'updated', SECTION: 'management', CSS: 'style'})
        third = label('r71', self.files)
        for action in ('--check', '--release', '--verify', '--check-rollback', '--rollback'):
            portal.publish(None, '', '', 'r71', NEW, lambda: None, action)
        self.assertEqual(self.deployments, [OLD, NEW, NEW, third, NEW])
        self.assertEqual(layout(self.active), Layout(NEW, {
            CSS: HISTORY, JS: OLD, NEXT: NEW, SECTION: NEW, entry: third}))
        self.assertEqual(len(self.active['spec']['volumes']), 3)

    def test_failed_browser_trial_restores_entry_with_both_generations(self):
        def broken():
            raise RuntimeError('trial failed')
        with self.assertRaisesRegex(RuntimeError, 'trial failed'):
            self.run_mode('release', broken)
        self.assertEqual(layout(self.active).active, OLD)
        self.assertIn(SECTION, layout(self.active).assets)
        self.run_mode('release')
        self.assertEqual(layout(self.active).active, NEW)

    def test_only_new_assets_are_added_and_complete_older_releases_still_work(self):
        self.run_mode('release')
        self.assertEqual(set(self.archives[NEW]), {*ENTRY, NEXT, SECTION})
        self.run_mode('verify')
        self.archives[NEW] = flat(SECOND)
        self.run_mode('verify')
        self.run_mode('rollback')
        self.run_mode('release')

    def test_entry_only_update_reuses_every_projected_file(self):
        self.active = compose(self.active, OLD, layout(self.active).assets)
        self.files = build('changed entry', {JS: 'original', CSS: 'style'})
        new = label('r71', self.files)
        self.run_mode('release')
        self.assertEqual(set(self.archives[new]), set(ENTRY))
        self.assertEqual(self.deployments, [new])
        self.run_mode('verify')
        self.run_mode('rollback')
        self.assertEqual(layout(self.active).assets, {CSS: HISTORY, JS: OLD})

    def test_older_manifest_is_checked_even_for_an_asset_not_in_new_entry(self):
        self.archives[OLD][JS] = 'different'
        with self.assertRaises(RuntimeError):
            self.run_mode('release')
        self.assertNotIn(NEW, self.archives)
        self.assertFalse(self.deployments)

    def test_unserved_copy_cannot_disagree_with_inherited_bytes(self):
        self.archives[OLD][CSS] = 'different'
        with self.assertRaises(RuntimeError):
            self.run_mode('release')
        self.assertNotIn(NEW, self.archives)
        self.assertFalse(self.deployments)

    def test_manifest_and_projection_disagreement_fails_before_writes(self):
        for path in ('index.html', 'assets/' + NEXT):
            with self.subTest(path=path), self.assertRaises(RuntimeError):
                self.files = {**SECOND, path: 'different'}
                self.run_mode('release')
        self.assertNotIn(NEW, self.archives)
        self.assertFalse(self.deployments)

    def test_already_staged_legacy_archive_is_usable_after_an_interruption(self):
        self.archives[NEW] = flat(SECOND)
        with patch.object(portal, 'k', return_value=json.dumps({
            'immutable': True, 'metadata': {'namespace': portal.NS, 'name': NEW},
            'data': self.archives[NEW],
        })):
            self.assertEqual(self.read_archive(NEW, {NEXT: 'app'}), self.archives[NEW])
            with self.assertRaises(RuntimeError):
                self.read_archive(NEW, {NEXT: 'different'})

    def test_manifest_rejects_duplicate_names_missing_sources_and_undeclared_bytes(self):
        files = layout(self.active).assets
        noncanonical = deepcopy(self.archives)
        noncanonical[OLD]['extra'] = 'untracked'
        with self.assertRaises(RuntimeError):
            portal.verify_catalog(files, noncanonical)
        with self.assertRaises(RuntimeError):
            portal.verify_catalog({JS: OLD}, self.archives)
        invalid = deepcopy(FIRST)
        manifest = json.loads(invalid['build-metadata.json'])
        manifest['files'].append(manifest['files'][0])
        invalid['build-metadata.json'] = json.dumps(manifest)
        with self.assertRaises(RuntimeError):
            portal.verify_catalog(files, {**self.archives, label('r72', invalid): flat(invalid)})

    def test_filename_collision_stops_before_switch(self):
        self.files = build('second', {NEXT: 'app', SECTION: 'management', CSS: 'different'})
        with self.assertRaisesRegex(RuntimeError, 'collision'):
            self.run_mode('release')
        self.assertEqual(set(self.archives), {HISTORY, OLD})
        self.assertEqual(self.deployments, [])


if __name__ == '__main__':
    unittest.main()

"""Local measurement and cleanup checks. No sessions or GPUs required."""

import copy
import hashlib
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from live_gpu import owner_cleanup
from live_gpu.qwen import analysis, prepare
from live_gpu.qwen.training.schedule import ordered, partition


class Evidence(unittest.TestCase):
    def test_queue_starts_at_submission_and_keeps_grant_expiry_separate(self):
        waiting = dict(
            created_at='2027-01-01T00:00:00Z',
            queued_at='2027-01-01T00:02:00Z',
            queue_expires_at='2027-01-02T00:00:00Z',
            approval_expires_at='2027-01-01T00:15:00Z',
        )
        grant = dict(valid_until='2027-01-01T08:15:00+08:00', dispatched_at='2027-01-01T00:03:00Z')
        analysis.verify_queue(waiting, grant)
        for wrong in (
            dict(queue_expires_at='2027-01-02T00:02:00Z'),
            dict(approval_expires_at=None),
            dict(queued_at='2027-01-01T00:04:00Z'),
            dict(placement=True),
            dict(deadline=True),
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                analysis.verify_queue({**waiting, **wrong}, grant)
        with self.assertRaises(ValueError):
            analysis.verify_queue(waiting, {**grant, 'dispatched_at': grant['valid_until']})

    def test_no_unweighted_rate_or_double_counted_interface(self):
        def segment(seconds):
            sample = dict(
                tx=15,
                rx=15,
                seconds=seconds,
                step_seconds=[seconds],
                allocated=888,
                gpu={
                    '0': dict(util_pct=72, peak_mib=2300, samples=5),
                    '1': dict(util_pct=67, peak_mib=2320, samples=5),
                },
            )
            peer = dict(sample, gpu={}, seconds=seconds / 2)
            return dict(
                start=0,
                stop=1,
                losses=[0.5],
                ranks=[sample, peer, sample, peer],
                stats=dict(seconds=seconds, steps=1, examples=32, prompt_tokens=1512),
            )

        report = dict(contract=dict(world=4, batch=32), segments=[segment(1), segment(3)])
        stats = analysis.throughput(report)
        self.assertEqual(stats['rate'], 16)
        self.assertEqual(stats['tokens_s'], 756)
        self.assertEqual(stats['gpu_mib'], [2300, 2320] * 2)
        self.assertEqual(stats['host_tx_gbps'], [60e-9, 60e-9])
        report['segments'][0]['stats']['seconds'] = 0.5
        with self.assertRaisesRegex(ValueError, 'time base'):
            analysis.throughput(report)

    def test_resume_requires_optimizer_rng_and_sample_offset(self):
        parts = [dict(start=i, stop=i + 1, losses=[0.4 - i * 0.1], identity=str(i)) for i in range(2)]
        run = dict(contract=dict(steps=2, batch=32), initial='zero', segments=parts, weights='done', after={})
        first = dict(run, segments=parts[:1])
        last = copy.deepcopy(dict(run, segments=parts[1:], resumed='0', consumed=32))
        self.assertTrue(analysis.resume_match(run, first, last)['final_state_equal'])
        last['segments'][0]['losses'] = [0.34]
        self.assertGreater(analysis.resume_match(run, first, last)['max_abs_loss_delta'], 0)
        with self.assertRaisesRegex(ValueError, 'restored state'):
            analysis.resume_match(run, first, dict(last, resumed='other'))
        with self.assertRaisesRegex(ValueError, 'replayed'):
            analysis.resume_match(run, first, dict(last, consumed=0))

    def test_disjoint_balanced_pairs(self):
        rows = [(i, str(i), 'x', i % 2) for i in range(10)]
        used = {('3', 'x')}

        class Tokenizer:
            def encode(self, *args, **kwargs):
                return type('Encoding', (), {'ids': [1, 2]})

        groups = [prepare.encode(rows, Tokenizer(), 4, used) for _ in range(2)]
        all_ids = [i for group in groups for i, _, _ in group]
        self.assertNotIn(3, all_ids)
        self.assertEqual(len(set(all_ids)), 8)
        for group in groups:
            self.assertEqual(sum(row[2] for row in group), 2)


class Batches(unittest.TestCase):
    def test_identical_updates_across_layouts(self):
        pool = [(i, i % 2) for i in range(4096)]
        for batch, steps in ((32, 96), (128, 64)):
            samples = ordered(pool, batch, steps, 283)
            self.assertEqual(len(samples), batch * steps)
            if batch == 32:
                self.assertEqual(samples, pool[:3072])
            else:
                self.assertNotEqual(samples[:4096], samples[4096:])
                for start in (0, 4096):
                    self.assertEqual(sorted(samples[start : start + 4096]), pool)
            for world in (1, 2, 4):
                ranks = [partition(samples, batch, i, world) for i in range(world)]
                local = batch // world
                combined = [
                    item
                    for step in range(steps)
                    for group in ranks
                    for item in group[step * local : (step + 1) * local]
                ]
                self.assertEqual(combined, samples)

    def test_incomplete_group(self):
        with self.assertRaises(ValueError):
            partition([1] * 32, 32, 3, 3)
        with self.assertRaises(ValueError):
            partition([1] * 31, 32, 0, 2)


class Communication(unittest.TestCase):
    def test_independent_payload_and_no_sync(self):
        report = dict(
            trainable=2,
            diagnostic_seconds=1,
            all_reduce=[
                dict(bytes=8, median=0.003, seconds=[0.003] * 9),
                dict(bytes=64 << 20, median=0.125, seconds=[0.125] * 9),
            ],
            probe=dict(
                local=dict(median=0.45, seconds=[0.45] * 8), synced=dict(median=0.5, seconds=[0.5] * 8)
            ),
        )
        result = analysis.communication(report)
        self.assertEqual(result['gradient_ms'], 3)
        self.assertEqual(result['large_payload_mib_s'], 512)
        self.assertAlmostEqual(result['difference'], 0.1)
        report['all_reduce'][1]['seconds'].pop()
        with self.assertRaisesRegex(ValueError, 'collective'):
            analysis.communication(report)


class Removal(unittest.TestCase):
    def test_linear_pair_requires_both_markers_before_any_removal(self):
        from contextlib import chdir

        with TemporaryDirectory() as name, chdir(name):
            root = Path('LabRuns')
            hashes = {}
            for key in ('before', 'after'):
                directory = root / key
                directory.mkdir(parents=True)
                (directory / 'console.log').write_text('done' if key == 'before' else 'pending')
                hashes[key] = {'console.log': 'log:done'}
            trees = {'LabRuns': hashes}
            with self.assertRaises(AssertionError):
                owner_cleanup.remove_exact(trees, uid=os.getuid())
            self.assertTrue((root / 'before' / 'console.log').is_file())
            (root / 'after' / 'console.log').write_text('done')
            owner_cleanup.remove_exact(trees, uid=os.getuid())
            self.assertEqual(list(root.iterdir()), [])

    def test_only_original_project_index_is_removable(self):
        from contextlib import chdir

        with TemporaryDirectory() as name, chdir(name):
            digest = hashlib.sha256(b'ok').hexdigest()
            trees = {root: {'trial': {'file': digest}} for root in ('projects', 'LabRuns', 'exchange')}
            for root in trees:
                path = Path(root, 'trial')
                path.mkdir(parents=True)
                (path / 'file').write_bytes(b'ok')
            project = Path('LabRuns/trial/project')
            for directory in ('src', 'outputs'):
                (project / directory).mkdir(parents=True)
                (project / directory / 'test').write_bytes(b'ok')
            trees['LabRuns']['trial']['project'] = {k: {'test': digest} for k in ('src', 'outputs')}
            index = project.parent / '.lab-project'
            index.write_bytes(b'project/src\0project/src/test\0project/outputs')
            with self.assertRaises(AssertionError):
                owner_cleanup.remove_exact(trees, uid=os.getuid(), exchange=Path('exchange'))
            self.assertTrue(index.is_file() and Path('projects/trial/file').is_file())
            index.write_bytes(b'project/src\0project/src/test')
            owner_cleanup.remove_exact(trees, uid=os.getuid(), exchange=Path('exchange'))
            self.assertFalse(any(Path(k, 'trial').exists() for k in trees))

    def test_mismatch_keeps_all_trees(self):
        with TemporaryDirectory() as name:
            from contextlib import chdir

            with chdir(name):
                digest = hashlib.sha256(b'ok').hexdigest()
                trees = {root: {'trial': {'file': digest}} for root in ('projects', 'LabRuns', 'exchange')}
                for root in trees:
                    item = Path(root, 'trial')
                    item.mkdir(parents=True)
                    (item / 'file').write_bytes(b'ok')
                bad = Path('exchange/trial/file')
                bad.write_bytes(b'unrelated')
                with self.assertRaises(AssertionError):
                    owner_cleanup.remove_exact(trees, uid=os.getuid(), exchange=Path('exchange'))
                self.assertTrue(all(Path(root, 'trial', 'file').exists() for root in trees))
                bad.unlink()
                bad.symlink_to(Path('projects/trial/file').resolve())
                with self.assertRaises(AssertionError):
                    owner_cleanup.remove_exact(trees, uid=os.getuid(), exchange=Path('exchange'))
                bad.unlink()
                bad.write_bytes(b'ok')
                extra = Path('LabRuns/trial/packages')
                extra.mkdir()
                other = extra / 'keep'
                other.write_bytes(b'user')
                with self.assertRaises(AssertionError):
                    owner_cleanup.remove_exact(trees, uid=os.getuid(), exchange=Path('exchange'))
                self.assertTrue(other.exists())
                other.unlink()
                owner_cleanup.remove_exact(trees, uid=os.getuid(), exchange=Path('exchange'))
                self.assertTrue(all(not Path(root, 'trial').exists() for root in trees))


if __name__ == '__main__':
    unittest.main()

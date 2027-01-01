"""Exercise the actual CPU and GPU entrypoints without loading PyTorch."""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

SERVICES = Path(__file__).resolve().parents[3] / 'services'
sys.path.insert(0, str(SERVICES / 'lab-runtime/internal/training'))
from lab_runner import checkpoints, preparation, snapshot
from lab_runner.paths import Reject


class ResumeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.src = self.home / 'projects'
        self.src.mkdir()
        (self.src / 'train.py').write_text('print("first")\n')
        (self.src / 'src').mkdir()
        (self.src / 'src' / 'train utils.py').write_text('EPOCHS=8\n')
        self.base = dict(project='projects', script='train.py', args=['--steps', '30'])
        self.parent = str(uuid.uuid4())
        self.sha = preparation.prepare(self.base, self.parent, self.home)
        self.run = self.home / 'LabRuns' / self.parent
        self.project = self.run / 'project'
        self.outputs = self.project / 'outputs'
        self.outputs.mkdir()
        self.file = self.outputs / 'checkpoint.safetensors'
        self.file.write_bytes(b'checkpoint 48')
        self.new_id = str(uuid.uuid4())
        self.request = dict(job_id=self.parent, argument='--resume')
        self.spec = dict(self.base, resume=self.request)

    @property
    def new(self):
        return self.run.parent / self.new_id

    def prepare(self):
        receipt = preparation.prepare(self.spec, self.new_id, self.home, expected=self.sha)
        return json.loads(receipt)['checkpoint']

    def test_restore_original_project_only_and_chain(self):
        # A different source file or a new result cannot silently change code.
        (self.src / 'train.py').write_text('print("second")')
        (self.project / 'temporary.py').write_text('do_not_import()')
        (self.outputs / 'checkpoint.safetensors.part').write_bytes(b'partial')
        (self.outputs / 'log.bin').touch()
        checkpoint = self.prepare()
        self.assertEqual(
            checkpoint,
            dict(
                path='outputs/checkpoint.safetensors',
                bytes=13,
                sha256=hashlib.sha256(b'checkpoint 48').hexdigest(),
            ),
        )
        snapshot.verify(self.spec, self.sha, self.new)
        self.assertEqual({p.name for p in (self.new / 'project').iterdir()}, {'train.py', 'src'})
        self.assertEqual((self.new / 'project/train.py').read_text(), 'print("first")\n')
        self.assertEqual(self.file.read_bytes(), b'checkpoint 48')
        self.request['job_id'] = self.new_id
        (self.new / 'project' / 'last.pt').write_bytes(b'new')
        self.new_id = str(uuid.uuid4())
        self.assertEqual(self.prepare()['path'], 'last.pt')

    def test_select_only_independent_checkpoints(self):
        cases = SERVICES / 'training-hardware/resume/testdata/selection.json'
        for case in json.loads(cases.read_text()):
            with self.subTest(path=case['path']):
                self.assertEqual(checkpoints.checkpoint_component(case['path']), case['component'])
                if case['component']:
                    part = self.project / case['path']
                    part.parent.mkdir(exist_ok=True, parents=True)
                    part.write_bytes(b'not a complete checkpoint')
                    self.request['path'] = case['path']
                    with self.assertRaisesRegex(Reject, 'checkpoint_invalid'):
                        self.prepare()
                    self.assertFalse(self.new.exists())

    def copied(self, path):
        target = self.src / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(b'old weights')
        self.parent = str(uuid.uuid4())
        self.request['job_id'] = self.parent
        self.sha = preparation.prepare(self.base, self.parent, self.home)
        self.run = self.home / 'LabRuns' / self.parent
        self.project = self.run / 'project'
        self.outputs = self.project / 'outputs'

    def test_ignore_inputs_before_ranking_including_legacy(self):
        self.copied('outputs/step-100.pt')
        (self.outputs / 'step-48.pt').write_bytes(b'fresh')
        self.assertEqual(self.prepare()['path'], 'outputs/step-48.pt')
        (self.run / snapshot.INDEX_NAME).unlink()
        self.new_id = str(uuid.uuid4())
        self.assertEqual(self.prepare()['path'], 'outputs/step-48.pt')

    def test_copied_file_needs_manual_selection_and_digest(self):
        self.copied('outputs/last.pt')
        with self.assertRaisesRegex(Reject, 'checkpoint_missing'):
            self.prepare()
        self.assertFalse(self.new.exists())
        self.request['path'] = 'outputs/last.pt'
        self.assertEqual(self.prepare()['bytes'], len(b'old weights'))
        self.new_id = str(uuid.uuid4())
        (self.outputs / 'last.pt').write_bytes(b'overwritten')
        with self.assertRaisesRegex(Reject, 'resume_project_changed'):
            self.prepare()
        self.assertFalse(self.new.exists())

    def test_input_directory_and_different_output_family(self):
        self.copied('outputs/checkpoint-900/optimizer.pt')
        (self.project / 'latest.pt').write_bytes(b'fresh')
        self.assertEqual(self.prepare()['path'], 'latest.pt')

    def test_missing_ambiguous_manual_and_partial(self):
        self.file.rename(self.outputs / 'last.pt.part')
        with self.assertRaisesRegex(Reject, 'checkpoint_missing'):
            self.prepare()
        self.assertFalse(self.new.exists())
        self.file.touch()
        with self.assertRaisesRegex(Reject, 'checkpoint_invalid'):
            self.prepare()
        (self.outputs / 'last.pt').write_bytes(b'second')
        with self.assertRaisesRegex(Reject, 'checkpoint_ambiguous'):
            self.prepare()
        self.request['path'] = 'outputs/last.pt'
        self.assertEqual(self.prepare()['bytes'], 6)

    def test_numbered_steps_are_numeric_and_newest_must_be_safe(self):
        self.file.rename(self.outputs / 'step-9.pt')
        (self.outputs / 'step-10.pt').touch()
        with self.assertRaisesRegex(Reject, 'checkpoint_invalid'):
            self.prepare()
        (self.outputs / 'step-10.pt').write_bytes(b'10')
        self.assertEqual(self.prepare()['path'], 'outputs/step-10.pt')

    def test_never_follow_links_or_devices(self):
        self.file.unlink()
        self.file.symlink_to(self.src / 'train.py')
        with self.assertRaisesRegex(Reject, 'checkpoint_invalid'):
            self.prepare()
        self.file.unlink()
        os.link(self.src / 'train.py', self.file)
        with self.assertRaisesRegex(Reject, 'unsafe_file'):
            self.prepare()
        self.file.unlink()
        os.mkfifo(self.file)
        with self.assertRaisesRegex(Reject, 'unsafe_file'):
            self.prepare()
        self.file.unlink()
        self.outputs.rmdir()
        self.outputs.symlink_to(self.src)
        with self.assertRaisesRegex(Reject, 'checkpoint_invalid'):
            self.prepare()
        self.assertFalse(self.new.exists())

    def test_changed_inventory_cannot_authorize_modified_source(self):
        extra = self.project / 'extra.py'
        extra.write_text('raise SystemExit')
        with (self.run / snapshot.INDEX_NAME).open('ab') as stream:
            stream.write(b'\0project/extra.py')
        with self.assertRaisesRegex(Reject, 'resume_project_changed'):
            self.prepare()
        self.assertFalse(self.new.exists())

    def test_no_output_when_source_snapshot_has_disappeared(self):
        (self.project / 'train.py').unlink()
        with self.assertRaisesRegex(Reject, 'resume_project_changed'):
            self.prepare()
        self.assertFalse(self.new.exists())

    def test_index_memory_is_bounded_and_bad_indexes_fail_closed(self):
        with patch.object(snapshot, 'INDEX_LIMIT', 12):
            tree = snapshot.Tree()
            tree.record('project/one')
            tree.record('project/two')
            self.assertIsNone(tree.index)
        for data in (b'', b'\xff'):
            (self.run / snapshot.INDEX_NAME).write_bytes(data)
            with self.assertRaisesRegex(Reject, 'resume_project_changed'):
                self.prepare()
            self.assertFalse(self.new.exists())

    def test_legacy_uses_identical_original_only(self):
        (self.run / snapshot.INDEX_NAME).unlink()
        self.prepare()
        self.new_id = str(uuid.uuid4())
        (self.src / 'train.py').write_text('print("edit")')
        with self.assertRaisesRegex(Reject, 'resume_project_changed'):
            self.prepare()
        self.assertFalse(self.new.exists())

    def test_readonly_mount_and_argument(self):
        proof = self.prepare()
        env = {}
        with self.assertRaisesRegex(Reject, 'checkpoint_changed'):
            checkpoints.resume_arguments(self.request, proof, env, self.outputs)
        self.assertFalse(env)
        with patch.object(os, 'fstatvfs') as flags:
            flags.return_value.f_flag = os.ST_RDONLY
            self.assertEqual(
                checkpoints.resume_arguments(self.request, proof, env, self.outputs),
                ['--resume', str(self.file)],
            )
            self.assertEqual(env['LAB_RESUME_CHECKPOINT'], str(self.file))
            self.assertEqual(env['LAB_RESUME_JOB_ID'], self.parent)
            self.assertEqual(env['LAB_RESUME_SHA256'], proof['sha256'])
            self.request['argument'] = 'env'
            self.assertEqual(checkpoints.resume_arguments(self.request, proof, {}, self.outputs), [])
            self.file.write_bytes(b'checkpoint 49')
            with self.assertRaisesRegex(Reject, 'checkpoint_changed'):
                checkpoints.resume_arguments(self.request, proof, {}, self.outputs)

    def test_fsdp_archive_is_opaque_during_preparation(self):
        path = self.outputs / 'last.fsdp.zip'
        self.file.rename(path)
        proof = self.prepare()
        self.assertEqual(proof['sha256'], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(proof['path'], 'outputs/last.fsdp.zip')

    def test_hf_checkpoint_directory(self):
        self.file.unlink()
        dest = self.outputs / 'checkpoint-100'
        dest.mkdir()
        for name in ('trainer_state.json', 'adapter_model.safetensors', 'optimizer.pt'):
            (dest / name).write_bytes(b'content')
        with self.assertRaisesRegex(Reject, 'checkpoint_invalid'):
            self.prepare()
        (dest / 'scheduler.pt').write_bytes(b'state')
        proof = self.prepare()
        self.assertEqual(proof['bytes'], 26)
        self.assertTrue(proof['directory'])
        self.request['argument'] = '--resume_from_checkpoint'
        with patch.object(os, 'fstatvfs') as flags:
            flags.return_value.f_flag = os.ST_RDONLY
            self.assertEqual(
                checkpoints.resume_arguments(self.request, proof, {}, self.outputs),
                ['--resume_from_checkpoint', str(dest)],
            )
            (dest / 'symlink').symlink_to(self.src / 'train.py')
            with self.assertRaisesRegex(Reject, 'checkpoint_changed'):
                checkpoints.resume_arguments(self.request, proof, {}, self.outputs)

    def test_trainer_shards_checked_before_dispatch(self):
        self.file.unlink()
        dest = self.outputs / 'checkpoint-1200'
        dest.mkdir()
        for name in (
            'trainer_state.json',
            'optimizer.pt',
            'scheduler.pt',
            'model.safetensors.index.json',
            'model-00001-of-00002.safetensors',
        ):
            (dest / name).write_bytes(b'state')
        with self.assertRaisesRegex(Reject, 'checkpoint_invalid'):
            self.prepare()
        self.assertFalse(self.new.exists())
        (dest / 'model-00002-of-00002.safetensors').write_bytes(b'second')
        proof = self.prepare()
        self.assertTrue(proof['directory'])
        with patch.object(os, 'fstatvfs') as flags:
            flags.return_value.f_flag = os.ST_RDONLY
            checkpoints.resume_arguments(self.request, proof, {}, self.outputs)
            (dest / 'model-00001-of-00002.safetensors').unlink()
            with self.assertRaisesRegex(Reject, 'checkpoint_changed'):
                checkpoints.resume_arguments(self.request, proof, {}, self.outputs)

    def test_weight_families_need_unambiguous_complete_numbering(self):
        first = 'pytorch_model-00001-of-00002.bin'
        second = 'pytorch_model-00002-of-00002.bin'
        index = 'pytorch_model.bin.index.json'
        self.assertTrue(checkpoints.complete_weights({first, second, index}))
        self.assertTrue(checkpoints.complete_weights({'adapter_model.safetensors'}))
        for names in (
            {first, second},
            {index, 'model.safetensors'},
            {first, second, index, 'pytorch_model.bin'},
            {first, index, 'pytorch_model-00002-of-00003.bin'},
            {first, index, 'pytorch_model-00000-of-00002.bin'},
            {first, index, 'pytorch_model-00003-of-00002.bin'},
            {first, index, 'pytorch_model-1-of-2.bin'},
            {first, index, 'pytorch_model-2-of-9999999999999999.bin'},
            {index, first, 'model-00002-of-00002.safetensors'},
        ):
            with self.subTest(names=names):
                self.assertFalse(checkpoints.complete_weights(names))

    def test_single_file_does_not_capture_other_outputs(self):
        parent = str(uuid.uuid4())
        original = dict(project='projects/train.py', single_file=True, script='train.py', args=[])
        self.sha = preparation.prepare(original, parent, self.home)
        self.request['job_id'] = parent
        self.spec = dict(original, resume=self.request)
        project = self.run.parent / parent / 'project'
        (project / 'last.pt').write_bytes(b'saved')
        (project / 'generated.py').write_text('print(1)')
        shutil.rmtree(self.src)
        self.prepare()
        self.assertEqual([file.name for file in (self.new / 'project').iterdir()], ['train.py'])

    def test_nested_data_not_duplicated_or_hashed(self):
        parent = str(uuid.uuid4())
        (self.src / 'samples').mkdir()
        (self.src / 'samples' / 'large').write_text('before')
        original = dict(self.base, input='projects/samples')
        self.sha = preparation.prepare(original, parent, self.home)
        self.request['job_id'] = parent
        self.spec = dict(original, resume=self.request)
        project = self.run.parent / parent / 'project'
        (project / 'last.pt').write_bytes(b'saved')
        (self.src / 'samples' / 'large').write_text('after')
        self.prepare()
        self.assertEqual(list((self.new / 'project' / 'samples').iterdir()), [])

    def test_deps_from_verified_parent_not_index(self):
        (self.src / 'requirements.txt').write_text('# empty\n')
        self.spec['requirements'] = True
        parent = str(uuid.uuid4())
        self.sha = preparation.prepare(dict(self.base, requirements=True), parent, self.home)
        self.request['job_id'] = parent
        project = self.run.parent / parent / 'project'
        (project / 'last.pt').write_bytes(b'well formed')
        shutil.rmtree(self.src)
        with patch.object(preparation, 'install', side_effect=AssertionError):
            self.prepare()
        snapshot.verify(self.spec, self.sha, self.new)
        (project.parent / 'packages' / 'changed').write_text('new code')
        self.new_id = str(uuid.uuid4())
        with self.assertRaisesRegex(Reject, 'resume_project_changed'):
            self.prepare()


if __name__ == '__main__':
    unittest.main()

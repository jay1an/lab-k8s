import contextlib
import importlib.metadata
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest import mock

SERVICES = Path(__file__).resolve().parents[3] / 'services'
sys.path.insert(0, str(SERVICES / 'lab-runtime/internal/training'))
from lab_runner import dependencies, entrypoint, launch, preparation, snapshot
from lab_runner.paths import D_FLAGS, Reject


class RunTest(unittest.TestCase):
    def test_only_explicit_distributed_launch_starts_workers(self):
        spec = dict(script='训练.py', args=['--epochs', '2', 'a b'], gpu_count=2)
        env = {}
        plain = launch.training_command(spec, env)
        self.assertEqual(plain[1:], ['-u', '-B', '训练.py', '--epochs', '2', 'a b'])
        self.assertEqual(env, {})
        spec['launcher'] = 'torchrun'
        multi = launch.training_command(spec, env)
        self.assertEqual(multi[-4:], plain[-4:])
        self.assertIn('--nnodes=1', multi)
        self.assertIn('--nproc-per-node=2', multi)
        self.assertIn('--master-addr=127.0.0.1', multi)
        self.assertIn('--max-restarts=0', multi)
        self.assertEqual(env['NCCL_SOCKET_IFNAME'], '=lo')
        for count, mode in [
            (1, 'torchrun'),
            (2, 'custom'),
            (0, 'python'),
            (9, 'torchrun'),
            (True, 'python'),
        ]:
            with self.assertRaisesRegex(Reject, 'bad_launch'):
                launch.training_command(dict(spec, gpu_count=count, launcher=mode), {})

    def test_group_launch_is_static_with_one_worker_per_local_gpu(self):
        spec = dict(script='distributed.py', gpu_count=4, node_count=2, launcher='torchrun')
        for rank in (0, 1):
            env = {'LAB_COORDINATOR_IP': '172.20.1.3'}
            command = launch.training_command(spec, env, {'rank': rank})
            self.assertTrue(
                {
                    '--nnodes=2',
                    '--nproc-per-node=2',
                    f'--node-rank={rank}',
                    '--master-addr=172.20.1.3',
                    '--max-restarts=0',
                }.issubset(command)
            )
            self.assertEqual(env['NCCL_SOCKET_IFNAME'], '=eth0')
            self.assertNotIn('LAB_COORDINATOR_IP', env)
        for addr in ['127.0.0.1', 'localhost', '1.2.3.4']:
            with self.assertRaises(Reject):
                launch.training_command(spec, {'LAB_COORDINATOR_IP': addr}, {'rank': 1})

    def test_card_count_and_model_checked_before_launch(self):
        profile = dict(
            product='Tesla T4',
            visible_memory_mib=15360,
            compute_capability='7.5',
            cuda='12.8',
            pytorch='2.7.1+cu128',
            cudnn='9.7.1',
        )
        spec = dict(gpu_count=2, launcher='torchrun')
        card = 'Tesla T4, 15360, 580.178.04, 7.5\n'
        with mock.patch.object(subprocess, 'check_output', return_value=card * 2) as smi:
            header = launch.device_header(spec, profile).decode()
            self.assertIn('2 × Tesla T4', header)
            self.assertIn('CUDA 12.8', header)
            for rows in [
                '',
                card,
                card * 3,
                card + card.replace('T4', 'V100'),
                card + card.replace('15360', '8192'),
                'bad\nrow',
            ]:
                smi.return_value = rows
                with self.assertRaisesRegex(Reject, 'gpu_mismatch'):
                    launch.device_header(spec, profile)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.project = self.home / '模型 1'
        self.project.mkdir()
        self.task = str(uuid.uuid4())
        self.output = self.home / 'LabRuns' / self.task
        self.spec = dict(
            project='模型 1', script='train.py', args=['--name', 'two words', '*', '; echo no']
        )
        (self.project / 'train.py').write_text(
            'import sys,json\nfrom pathlib import Path\nPath("args").write_text(json.dumps(sys.argv[1:]))\nprint("train ok")\n'
        )
        self.addCleanup(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))

    def prepare(self):
        return preparation.prepare(self.spec, self.task, self.home)

    def test_single_script_never_lists_siblings(self):
        entry = self.home / '训练 脚本.py'
        entry.write_text('print(42)')
        (self.home / 'requirements.txt').write_text('unknown')
        (self.home / 'unrelated').symlink_to('模型 1')
        self.spec.update(project=entry.name, script=entry.name, single_file=True)
        with mock.patch.object(os, 'scandir', side_effect=AssertionError('listed parent')):
            digest = self.prepare()
        self.assertEqual([p.name for p in (self.output / 'project').iterdir()], [entry.name])
        snapshot.verify(self.spec, digest, self.output)
        self.spec['requirements'] = True
        with self.assertRaisesRegex(Reject, 'bad_path'):
            self.prepare()
        self.spec.update(requirements=False, script='different.py')
        with self.assertRaisesRegex(Reject, 'bad_path'):
            self.prepare()

    def test_solo_entry_rejects_non_regular_files(self):
        self.spec.update(project='train.py', script='train.py', single_file=True)
        entry = self.home / 'train.py'
        with self.assertRaisesRegex(Reject, 'script_missing'):
            self.prepare()
        entry.symlink_to(self.project / 'train.py')
        with self.assertRaisesRegex(Reject, 'unsafe_file'):
            self.prepare()
        self.assertFalse(self.output.exists())

    def test_nas_input_must_be_read_only_and_resolve_before_allocation(self):
        root = self.home / 'library'
        root.mkdir()
        (root / 'flowers').mkdir()
        self.spec.update(input_source='datasets', input='flowers')
        real_open, real_stat = os.open, os.fstatvfs

        def open_volume(name, *args, **kwargs):
            return real_open(root if name == '/datasets' else name, *args, **kwargs)

        def filesystem(fd):
            if os.path.samestat(os.fstat(fd), root.stat()):
                return mock.Mock(f_flag=os.ST_RDONLY)
            return real_stat(fd)

        with mock.patch.object(os, 'open', open_volume):
            with self.assertRaisesRegex(Reject, 'unsafe_file'):
                self.prepare()
            with mock.patch.object(os, 'fstatvfs', filesystem):
                self.spec['input'] = 'absent'
                with self.assertRaises(FileNotFoundError):
                    self.prepare()
                self.assertFalse(self.output.exists())
                self.spec['input'] = '.'
                other = str(uuid.uuid4())
                whole = preparation.prepare(self.spec, other, self.home)
                snapshot.verify(self.spec, whole, self.home / 'LabRuns' / other)
                self.spec['input'] = 'flowers'
                digest = self.prepare()
                snapshot.verify(self.spec, digest, self.output)
        self.assertEqual([p.name for p in (self.output / 'project').iterdir()], ['train.py'])

    def test_run_with_separate_snapshot(self):
        for name in ('.env', '.ssh', 'venv', '__pycache__'):
            (self.project / name).mkdir()
            (self.project / name / 'ignore').write_text('ignore')
        fingerprint = self.prepare()
        (self.project / 'train.py').write_text('raise SystemExit(4)')
        self.assertEqual({p.name for p in (self.output / 'project').iterdir()}, {'train.py'})
        self.assertEqual(launch.train(self.spec, fingerprint, str(self.output)), 0)
        self.assertEqual((self.output / 'console.log').read_text(), 'train ok\n')
        self.assertEqual(json.loads((self.output / 'project/args').read_text()), self.spec['args'])
        self.assertFalse((self.project / 'args').exists())

    def test_background_writer_cannot_hold_an_exited_training_command(self):
        # A second writer models stdout inherited by a logging helper. It
        # stays open past process exit but never writes any bytes itself.
        (self.project / 'train.py').write_text('print("last line")\nraise SystemExit(17)\n')
        fingerprint = self.prepare()
        original_popen = subprocess.Popen
        closed_by_guard = threading.Event()
        reader, writer = os.pipe()
        pipe = os.fdopen(reader, 'rb')

        def spawn(*args, **kwargs):
            kwargs['stdout'] = writer
            child = original_popen(*args, **kwargs)
            child.stdout = pipe
            return child

        def abandon():
            closed_by_guard.set()
            os.close(writer)

        guard = threading.Timer(3, abandon)
        guard.start()
        try:
            with mock.patch.object(subprocess, 'Popen', spawn):
                self.assertEqual(launch.train(self.spec, fingerprint, str(self.output)), 17)
            self.assertFalse(closed_by_guard.is_set(), 'training waited for an unrelated writer')
            self.assertEqual((self.output / 'console.log').read_bytes(), b'last line\n')
        finally:
            guard.cancel()
            guard.join()
            if not closed_by_guard.is_set():
                os.close(writer)
            pipe.close()

    def test_relay_preserves_both_output_streams_across_many_pipe_buffers(self):
        program = (
            'import sys; sys.stdout.buffer.write(bytes(range(256)) * 2048); '
            "sys.stdout.flush(); sys.stderr.buffer.write('最后一行'.encode())"
        )
        expected = bytes(range(256)) * 2048 + '最后一行'.encode()
        log, console = io.BytesIO(), io.BytesIO()
        with subprocess.Popen(
            [sys.executable, '-IBc', program], stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        ) as process:
            self.assertEqual(launch.relay(process, log, console), 0)
        self.assertEqual(log.getvalue(), expected)
        self.assertEqual(console.getvalue(), expected)

    def test_relay_waits_for_launcher_that_closes_stdout_early(self):
        script = 'import os, time; os.close(1); time.sleep(0.15); os._exit(7)'
        with subprocess.Popen([sys.executable, '-IBc', script], stdout=subprocess.PIPE) as process:
            self.assertEqual(launch.relay(process, io.BytesIO(), io.BytesIO()), 7)

    def test_log_error_stops_and_reaps_launcher(self):
        (self.project / 'train.py').write_text('import time\ntime.sleep(60)\n')
        launched = []

        def write_failed(process, *_):
            launched.append(process)
            raise OSError('log unavailable')

        with mock.patch.object(launch, 'relay', write_failed):
            with self.assertRaisesRegex(OSError, 'log unavailable'):
                launch.train(self.spec, self.prepare(), str(self.output))
        self.assertEqual(launched[0].returncode, -signal.SIGTERM)
        self.assertTrue(launched[0].stdout.closed)

    def test_train_maps_signal_exit_and_restores_original_handler(self):
        previous = signal.getsignal(signal.SIGTERM)
        (self.project / 'train.py').write_text('import os, signal\nos.kill(os.getpid(), signal.SIGTERM)\n')
        self.assertEqual(launch.train(self.spec, self.prepare(), str(self.output)), 143)
        self.assertIs(signal.getsignal(signal.SIGTERM), previous)

    def test_runtime_examples_ignore_home_directories(self):
        # Neither an existing project named "linear" nor an external mount is a source.
        (self.home / 'linear').symlink_to(self.project)
        for count, script in [(1, 'train.py'), (2, 'train_ddp.py')]:
            task = str(uuid.uuid4())
            spec = dict(script=script, project_source='example', project='linear', gpu_count=count, args=[])
            content = (SERVICES / 'lab-runtime/internal/training/examples' / script).read_text()
            with self.assertRaisesRegex(Reject, 'bad_path'):
                preparation.prepare(spec, task, self.home)
            digest = preparation.prepare(spec, task, self.home, example=content)
            run = self.home / 'LabRuns' / task
            snapshot.verify(spec, digest, run)
            self.assertEqual((run / 'project' / script).read_text(), content)
            self.assertEqual([p.name for p in (run / 'project').iterdir()], [script])
            with self.assertRaises(FileExistsError):
                preparation.prepare(spec, task, self.home, example=content)
        self.assertFalse((self.project / 'train_ddp.py').exists())

    def test_changed_copy(self):
        digest = self.prepare()
        (self.output / 'project/train.py').write_text('raise SystemExit(5)')
        with self.assertRaisesRegex(Reject, 'project_changed'):
            snapshot.verify(self.spec, digest, self.output)

    def test_exchange_project_and_nested_input(self):
        cloud = self.home / 'exchange'
        cloud.mkdir()
        self.project.rename(cloud / self.project.name)
        data = cloud / self.project.name / '图像'
        data.mkdir()
        with (data / 'sample').open('wb') as stream:
            stream.truncate(600 << 20)
        spec = dict(self.spec, project_source='exchange', input='模型 1/图像', input_source='exchange')
        with self.assertRaisesRegex(Reject, 'unsafe_file'):
            preparation.prepare(spec, self.task, self.home, cloud)
        readonly = mock.Mock(f_flag=os.ST_RDONLY)
        with mock.patch.object(os, 'fstatvfs', side_effect=[readonly, os.statvfs(self.home)]):
            preparation.prepare(spec, self.task, self.home, cloud)
        self.assertFalse((cloud / 'LabRuns').exists())
        self.assertTrue((self.output / 'project/train.py').is_file())
        self.assertEqual(list((self.output / 'project/图像').iterdir()), [])

    def test_exchange_input_preserves_similarly_named_home_code(self):
        cloud = self.home / 'exchange'
        (cloud / '模型 1/data').mkdir(parents=True)
        (self.project / 'data').mkdir()
        (self.project / 'data/model.py').write_text('print(1)')
        spec = dict(self.spec, input_source='exchange', input='模型 1/data')
        with mock.patch.object(
            os, 'fstatvfs', side_effect=[mock.Mock(f_flag=os.ST_RDONLY), os.statvfs(self.home)]
        ):
            preparation.prepare(spec, self.task, self.home, cloud)
        self.assertEqual((self.output / 'project/data/model.py').read_text(), 'print(1)')

    def test_capacity_rejection_before_copy(self):
        with mock.patch.object(os, 'fstatvfs', return_value=mock.Mock(f_bavail=0, f_frsize=4096)):
            with self.assertRaisesRegex(Reject, 'storage_full'):
                self.prepare()
        self.assertFalse(self.output.exists())

    def test_nested_data_is_never_copied_or_used_for_the_code_digest(self):
        data = self.project / '样本' / 'train 1'
        data.mkdir(parents=True)
        self.spec['input'] = str(data.relative_to(self.home))
        with (data / 'large').open('wb') as f:
            f.truncate(600 << 20)
        # Same prefix and sibling directory, but this belongs to the project.
        sibling = data.with_name('train 10')
        sibling.mkdir()
        (sibling / 'v').write_text('small')
        digest = self.prepare()
        alias = self.output / 'project' / '样本' / 'train 1'
        self.assertEqual(list(alias.iterdir()), [])
        self.assertEqual((alias.with_name('train 10') / 'v').read_text(), 'small')
        (data / 'new').write_text('x')
        again = preparation.prepare(self.spec, str(uuid.uuid4()), self.home)
        self.assertEqual(digest, again)
        # The live Pod mount is checked separately on both nodes. Emulate only
        # the mount predicate here, including no reads below the alias.
        (alias / 'large').touch()
        with mock.patch.object(snapshot, 'check_mount') as guard:
            snapshot.verify(self.spec, digest, self.output)
            guard.assert_called_once()
            (alias.with_name('train 10') / 'v').write_text('changed')
            with self.assertRaisesRegex(Reject, 'project_changed'):
                snapshot.verify(self.spec, digest, self.output)

    def test_both_paths_must_be_the_same_read_only_directory(self):
        data = self.project / 'samples'
        data.mkdir()
        fd = os.open(data, D_FLAGS)
        self.addCleanup(os.close, fd)
        for same, first, second in [
            (False, True, True),
            (True, False, True),
            (True, True, False),
            (True, True, True),
        ]:
            with self.subTest(same=same, first=first, second=second):
                origin = os.open(data if same else self.project, D_FLAGS)
                flags = [mock.Mock(f_flag=os.ST_RDONLY if v else 0) for v in (first, second)]
                with (
                    mock.patch.object(os, 'open', return_value=origin) as op,
                    mock.patch.object(os, 'fstatvfs', side_effect=flags),
                ):
                    if same and first and second:
                        snapshot.check_mount(fd)
                    else:
                        with self.assertRaisesRegex(Reject, 'project_changed'):
                            snapshot.check_mount(fd)
                    op.assert_called_once_with('/input', D_FLAGS)

    def test_invalid_input_or_project_leaves_no_snapshot(self):
        for issue in [
            'script_missing',
            'requirements_missing',
            'bad_requirements',
            'project_too_large',
            'bad_path',
        ]:
            with self.subTest(issue=issue):
                spec = dict(self.spec)
                if issue == 'script_missing':
                    spec['script'] = 'unknown.py'
                elif issue in ('requirements_missing', 'bad_requirements'):
                    spec['requirements'] = True
                    if issue == 'bad_requirements':
                        (self.project / 'requirements.txt').write_text('bad==name==123')
                elif issue == 'project_too_large':
                    with (self.project / 'huge').open('wb') as f:
                        f.truncate((512 << 20) + 1)
                else:
                    (self.project / 'src').mkdir()
                    (self.project / 'src' / 'main.py').write_text('print(1)')
                    spec.update(input='模型 1/src', script='src/main.py')
                with self.assertRaisesRegex(Reject, issue):
                    preparation.prepare(spec, self.task, self.home)
                self.assertFalse((self.home / 'LabRuns').exists())
                for name in ('huge', 'requirements.txt'):
                    (self.project / name).unlink(missing_ok=True)

    def test_external_input_keeps_a_similarly_named_folder(self):
        for name in ('模型 1a/data', '模型 1/data'):
            d = self.home / name
            d.mkdir(parents=True)
            (d / 'label').write_text(name)
        self.spec['input'] = '模型 1a/data'
        digest = self.prepare()
        snapshot.verify(self.spec, digest, self.output)
        self.assertEqual((self.output / 'project/data/label').read_text(), '模型 1/data')

    def test_ignored_environment_is_not_an_entrypoint(self):
        folder = self.project / 'env2'
        folder.mkdir()
        (folder / 'pyvenv.cfg').touch()
        (folder / 'main.py').touch()
        with self.assertRaisesRegex(Reject, 'script_missing'):
            preparation.prepare(dict(self.spec, script='env2/main.py'), self.task, self.home)
        self.assertFalse((self.home / 'LabRuns').exists())

    def test_unselected_input_is_an_ordinary_copy(self):
        (self.project / 'input').mkdir()
        (self.project / 'input' / 'x').write_bytes(b'test')
        digest = self.prepare()
        snapshot.verify(self.spec, digest, self.output)
        self.assertEqual((self.output / 'project/input/x').read_bytes(), b'test')

    def test_private(self):
        for name in ('id_rsa', 'credentials.json', 'test.pem', 'sample.key', 'link', 'pipe', 'hardlink'):
            self.task = str(uuid.uuid4())
            entry = self.project / name
            if name == 'link':
                entry.symlink_to(self.home)
            elif name == 'pipe':
                os.mkfifo(entry)
            elif name == 'hardlink':
                os.link(self.project / 'train.py', entry)
            else:
                entry.write_text('ignore')
            with self.assertRaisesRegex(Reject, 'unsafe_file'):
                self.prepare()
            self.assertFalse((self.home / 'LabRuns').exists())
            entry.unlink()

    def test_entry_validation_is_isolated_before_writing(self):
        ran = self.home / 'must-not-execute'
        module = f'from pathlib import Path\nPath({str(ran)!r}).touch()'
        (self.project / 'ast.py').write_text(module)
        entry = self.project / 'train.py'
        for data, reason in [
            (b'', 'script_empty'),
            (b'# notes only', 'script_empty'),
            (b'pass\nif : # private-content', 'script_syntax'),
            (b'return 1', 'script_syntax'),
            (b'print(123)\x00', 'script_syntax'),
        ]:
            with self.subTest(reason=reason):
                entry.write_bytes(data)
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    with self.assertRaisesRegex(Reject, reason):
                        self.prepare()
                self.assertNotIn('private-content', output.getvalue())
                if b'private-content' in data:
                    self.assertIn('第 2 行', output.getvalue())
                self.assertFalse(self.output.exists())
        entry.write_text(module)
        self.prepare()
        self.assertFalse(ran.exists())

    def test_preparation_binds_the_checked_entry_to_the_copy(self):
        fd = os.open(self.project, D_FLAGS)
        self.addCleanup(os.close, fd)
        expected = entrypoint.check_script(fd, 'train.py')
        (self.project / 'train.py').write_text('raise SystemExit(10)')
        with self.assertRaisesRegex(Reject, 'project_changed'):
            entrypoint.check_script(fd, 'train.py', expected=expected)

    def test_dependency_policy_preserves_the_image_and_rejects_overrides(self):
        fd = os.open(self.project, D_FLAGS)
        self.addCleanup(os.close, fd)
        req = self.project / 'requirements.txt'
        with mock.patch.object(importlib.metadata, 'version', return_value='2.7.1+cu128'):
            req.write_text('\ufefftorch == 2.7.1\nnumpy >= 2, <3\ntest-wheel~=2.8.0\n')
            self.assertEqual(dependencies.packages(fd), ['test-wheel~=2.8.0'])
            req.write_text('pillow==2.7.1\nPillow>=3')
            self.assertEqual(dependencies.packages(fd), ['Pillow==2.7.1,>=3'])
            for name in ['Torch', 'NVIDIA_cublas-cu12', 'nvidia.cudnn', 'nvidia--driver']:
                req.write_text(f'{name}==9.0')
                with self.assertRaisesRegex(Reject, 'incompatible_base'):
                    dependencies.packages(fd)
            for text in [
                b'pillow\n' * 81,
                b'x; python_version > "3"',
                b'.\\private',
                b'-f https://fake',
                b'\xff',
                b'torch @ http://fake',
            ]:
                req.write_bytes(text)
                with self.assertRaisesRegex(Reject, 'bad_requirements'):
                    dependencies.packages(fd)
        req.write_text('some-test-wheel')
        hidden = mock.Mock(metadata={'Name': 'Torch'})
        with (
            mock.patch.object(dependencies, 'packages', return_value=['some-test-wheel']),
            mock.patch.object(subprocess, 'run') as pip,
            mock.patch.object(importlib.metadata, 'distributions', return_value=[hidden]),
        ):
            with self.assertRaisesRegex(Reject, 'incompatible_base'):
                dependencies.install(fd, fd, snapshot.Tree())
            self.assertIn('--only-binary=:all:', pip.call_args[0][0])
        self.assertFalse((self.project / 'packages').exists())

    def test_namespace(self):
        (self.home / 'LabRuns').symlink_to(self.project)
        with self.assertRaises(OSError):
            self.prepare()
        self.assertFalse((self.project / self.task).exists())

    def test_requirements(self):
        fd = os.open(self.project, D_FLAGS)
        self.addCleanup(os.close, fd)
        for text in [
            '-e ./src',
            '-r other.txt',
            '--index-url https://x',
            'https://x/archive',
            'git+https://x',
            'x @ file://x',
        ]:
            (self.project / 'requirements.txt').write_text(text)
            with self.assertRaisesRegex(Reject, 'bad_requirements'):
                dependencies.packages(fd)
        (self.project / 'requirements.txt').write_text('test-lab-58==1.2.3 # a\n')
        self.assertEqual(dependencies.packages(fd), ['test-lab-58==1.2.3'])


if __name__ == '__main__':
    unittest.main()

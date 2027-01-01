"""Install the pinned Python-only training dependencies once per ephemeral Pod."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import torch
import torch.distributed as dist


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def check(ok, label):
    if not ok:
        raise RuntimeError(label)


def barrier():
    if dist.is_initialized():
        dist.barrier()


def install(source, dest):
    # No network, resolution or source builds. The lock travels with the
    # snapshotted project, separately from the read-only drive.
    lock = json.loads(Path('wheels.json').read_text())
    with TemporaryDirectory(dir='/tmp') as tmp, ZipFile(source) as archive:
        check(sorted(archive.namelist()) == sorted(lock), 'offline inventory')
        wheels = []
        for name, digest in lock.items():
            check(name == Path(name).name and name.endswith('.whl'), 'wheel name')
            wheel = Path(tmp, name)
            wheel.write_bytes(archive.read(name))
            check(sha(wheel) == digest, 'wheel digest')
            wheels.append(wheel)
        subprocess.run([sys.executable, '-IB', '-m', 'pip', '--isolated',
                        '--disable-pip-version-check', 'install', '--no-index', '--no-deps',
                        '--only-binary=:all:', '--no-cache-dir', '--no-compile', '--quiet',
                        '--target', dest, *wheels], check=True, timeout=70)


@contextmanager
def runtime(source, plan):
    from datetime import timedelta

    os.environ.update(HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1', TOKENIZERS_PARALLELISM='false',
                      OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', CUBLAS_WORKSPACE_CONFIG=':4096:8')
    local = int(os.environ.get('LOCAL_RANK', 0))
    world = int(os.environ.get('WORLD_SIZE', 1))
    rank = int(os.environ.get('RANK', 0))
    check(world == plan['cards'] and world in (1, 2, 4) and torch.cuda.device_count() == min(2, world)
          and local == rank % 2 and 0 <= rank < world, 'unexpected process placement')
    check(os.statvfs(source).f_flag & os.ST_RDONLY, 'training input must be read-only')
    torch.set_num_threads(1)
    torch.cuda.set_device(local)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(283)
    if world > 1:
        dist.init_process_group('nccl', device_id=torch.device('cuda', local), timeout=timedelta(seconds=100))
    try:
        dest = Path('/tmp/qwen-libs')
        if local == 0:
            for name, digest in plan['files'].items():
                check(name == Path(name).name and sha(source / name) == digest, 'input changed: ' + name)
            install(source / 'offline.zip', dest)
        barrier()
        sys.path.insert(0, str(dest))
        print(f'进程 {rank+1}/{world}  GPU {local}  {torch.cuda.get_device_name()}  verified', flush=True)
        yield rank, world, local
    finally:
        if dist.is_initialized():
            dist.destroy_process_group()

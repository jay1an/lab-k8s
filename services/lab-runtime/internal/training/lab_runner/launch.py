"""Verify the prepared copy and supervise the selected training process group."""

import contextlib
import fcntl
import ipaddress
import os
import re
import selectors
import signal
import subprocess
import sys

from .checkpoints import resume_arguments
from .paths import D_FLAGS, NEW_FILE, Reject
from .snapshot import verify


def training_command(spec, env, group=None):
    """Launch once unless the author explicitly requested one process per GPU."""
    count = spec.get('gpu_count', 1)
    launcher = spec.get('launcher', 'python')
    if type(count) is not int or not 1 <= count <= 8:
        raise Reject('bad_launch')
    args = [spec['script'], *(spec.get('args') or [])]
    hosts = spec.get('node_count', 1)
    if hosts == 2:
        if not group or group.get('rank') not in (0, 1) or count % 2 or launcher != 'torchrun':
            raise Reject('bad_launch')
        try:
            ip = ipaddress.IPv4Address(env.pop('LAB_COORDINATOR_IP'))
        except (ValueError, KeyError) as exc:
            raise Reject('bad_launch') from exc
        if not ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified:
            raise Reject('bad_launch')
        env.update(
            NCCL_SOCKET_IFNAME='=eth0', GLOO_SOCKET_IFNAME='eth0', NCCL_IB_DISABLE='1', OMP_NUM_THREADS='1'
        )
        return [
            sys.executable,
            '-I',
            '-B',
            '-m',
            'torch.distributed.run',
            '--nnodes=2',
            f'--nproc-per-node={count // 2}',
            '--max-restarts=0',
            '--rdzv-backend=static',
            '--node-rank=' + str(group['rank']),
            '--master-addr=' + str(ip),
            '--master-port=29500',
            *args,
        ]
    if group is not None or hosts != 1:
        raise Reject('bad_launch')
    if launcher == 'python':
        return [sys.executable, '-u', '-B', *args]
    if launcher != 'torchrun' or count < 2:
        raise Reject('bad_launch')

    # Each Job has a private network namespace. A static loopback rendezvous
    # needs no DNS, service, open port on the host or cluster network changes.
    # Isolate the launcher from project modules. Workers still see packages.
    env.update(NCCL_SOCKET_IFNAME='=lo', GLOO_SOCKET_IFNAME='lo', NCCL_IB_DISABLE='1', OMP_NUM_THREADS='1')
    return [
        sys.executable,
        '-I',
        '-B',
        '-m',
        'torch.distributed.run',
        '--nnodes=1',
        f'--nproc-per-node={count}',
        '--max-restarts=0',
        '--rdzv-backend=static',
        '--master-addr=127.0.0.1',
        '--master-port=29500',
        *args,
    ]


def device_header(spec, profile, group=None):
    """Check the GPUs visible inside this Pod before starting student code."""
    try:
        output = subprocess.check_output(
            [
                'nvidia-smi',
                '--query-gpu=name,memory.total,driver_version,compute_cap',
                '--format=csv,noheader,nounits',
            ],
            text=True,
            timeout=10,
            stderr=subprocess.DEVNULL,
        )
        cards = [[v.strip() for v in line.split(',')] for line in output.splitlines()]
        if len(cards) != spec['gpu_count'] // spec.get('node_count', 1) or not cards:
            raise Reject('gpu_mismatch')
        for name, memory, driver, compute in cards:
            if (
                name != profile['product']
                or int(memory) < profile['visible_memory_mib']
                or compute != profile['compute_capability']
                or not re.fullmatch(r'[0-9]+[.][0-9]+(?:[.][0-9]+)?', driver)
                or driver != cards[0][2]
                or (group and driver != group['driver'])
            ):
                raise Reject('gpu_mismatch')
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise Reject('gpu_mismatch') from exc
    return (
        f'{len(cards)} × {name} · {memory} MiB/GPU · SM {compute} · NVIDIA {driver}\n'
        f'Python {sys.version.split()[0]} · PyTorch {profile["pytorch"]} · CUDA {profile["cuda"]} · '
        f'cuDNN {profile["cudnn"]} · {spec.get("launcher", "python")}\n'
    ).encode()


def relay(process, log, console):
    """Wait for the selected Python or torchrun command, not inherited writers.

    The launcher owns the container lifetime. Once it exits, a background
    logger must not keep the GPU busy. Drain at most one Linux pipe capacity
    so queued final output survives even if another writer is still active.
    """
    pipe = process.stdout

    def forward(limit=32768):
        block = pipe.read1(min(limit, 32768))
        if not block:
            return 0
        log.write(block)
        log.flush()
        console.write(block)
        console.flush()
        return len(block)

    with selectors.DefaultSelector() as events:
        events.register(pipe, selectors.EVENT_READ)
        while process.poll() is None:
            if events.select(timeout=0.25) and not forward():
                # A script is also allowed to close stdout before it finishes.
                return process.wait()

    remaining = fcntl.fcntl(pipe.fileno(), fcntl.F_GETPIPE_SZ)
    os.set_blocking(pipe.fileno(), False)
    while remaining:
        count = forward(remaining)
        if not count:
            break
        remaining -= count
    return process.returncode


def train(spec, contract, root='/run/lab', hardware=None, group=None, checkpoint=None):
    if spec.get('input'):
        # The user program sees only the selected directory, even if the
        # project came from a different disk. Refuse a writable substitute.
        fd = os.open('/input', D_FLAGS)
        try:
            if not os.fstatvfs(fd).f_flag & os.ST_RDONLY:
                raise Reject('project_changed')
        finally:
            os.close(fd)
    verify(spec, contract, root)
    env = dict(os.environ, HOME='/tmp', PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1')
    if spec.get('requirements'):
        env['PYTHONPATH'] = root + '/packages'
    command = training_command(spec, env, group)
    command.extend(resume_arguments(spec.get('resume'), checkpoint, env))
    console = '/console-peer.log' if group and group['rank'] else '/console.log'
    with os.fdopen(os.open(root + console, NEW_FILE, 0o600), 'wb') as log:
        if hardware:
            header = device_header(spec, hardware, group)
            log.write(header)
            log.flush()
            sys.stdout.buffer.write(header)
            sys.stdout.buffer.flush()
        if checkpoint:
            info = ('续训输入 ' + checkpoint['path'] + ' · SHA-256 ' + checkpoint['sha256'] + '\n').encode()
            log.write(info)
            log.flush()
            sys.stdout.buffer.write(info)
            sys.stdout.buffer.flush()
        process = subprocess.Popen(
            command,
            cwd=root + '/project',
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

        def stop(*_):
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGTERM)

        previous = signal.signal(signal.SIGTERM, stop)
        try:
            code = relay(process, log, sys.stdout.buffer)
        finally:
            signal.signal(signal.SIGTERM, previous)
            process.stdout.close()
            if process.poll() is None:
                # A full results disk or a disconnected console can abort relay
                # before the launcher exits. Reap it even if it ignores SIGTERM.
                stop()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=2)
        return code if code >= 0 else 128 - code

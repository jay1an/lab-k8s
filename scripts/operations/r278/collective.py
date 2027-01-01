"""Read-only GPU topology and short, in-memory peer benchmarks. No storage mounts."""

from contextlib import closing
from datetime import timedelta
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import sys
import time

RANK = int(os.environ['NODE_RANK'])
CARDS = int(os.environ['CARDS'])
MASTER = os.environ.get('PEER')
MIB = 1 << 20


def peer():
    if RANK == 0:
        with socket.socket() as server:
            server.settimeout(120)
            server.bind(('', 29810))
            server.listen(1)
            channel, _ = server.accept()
            return channel
    for _ in range(75):
        try:
            return socket.create_connection((MASTER, 29810), timeout=2)
        except OSError:
            time.sleep(1)
    raise TimeoutError('no TCP peer')


def transfer(channel, sender):
    block = bytes(MIB)
    buf = bytearray(MIB)
    amount = 128 * MIB
    start = time.perf_counter()
    if sender:
        for _ in range(amount // len(block)):
            channel.sendall(block)
        if channel.recv(1) != b'Y':
            raise ValueError('incomplete peer read')
    else:
        remaining = amount
        while remaining > 0:
            received = channel.recv_into(buf, min(remaining, len(buf)))
            if not received:
                raise EOFError('peer disconnected')
            remaining -= received
        channel.sendall(b'Y')
    return amount * 8 / (time.perf_counter() - start) / 1e9


def node():
    topo = subprocess.check_output(['nvidia-smi', 'topo', '-m'], text=True)
    print('GPU topology', topo, flush=True)
    print(subprocess.check_output(['nvidia-smi',
        '--query-gpu=name,memory.total,driver_version,pcie.link.gen.max,pcie.link.width.max',
        '--format=csv,noheader'], text=True), flush=True)
    drivers = subprocess.check_output(
        ['nvidia-smi', '--query-gpu=driver_version', '--format=csv,noheader'], text=True
    ).splitlines()
    if len(drivers) != CARDS or len(set(drivers)) != 1:
        raise RuntimeError('unexpected number or version of GPU drivers')
    print('DRIVER', drivers[0], flush=True)
    with closing(peer()) as channel:
        channel.settimeout(20)
        # Time sender-to-ack rather than the receiver's wait for allocation.
        for source in [0, 1]:
            samples = [transfer(channel, RANK == source) for _ in range(4)]
            if RANK == source:
                print('TCP', json.dumps(dict(source=source, median_gbit_s=round(statistics.median(samples[1:]), 3),
                                              samples=[round(v, 3) for v in samples[1:]])), flush=True)
    script = Path('/tmp/collective.py')
    script.write_text(os.environ['WORKLOAD'])
    # Both hosts participate in the same fixed-size group, no retries.
    os.execv(sys.executable, [sys.executable,'-I','-B','-m','torch.distributed.run',
             '--nnodes=2', f'--nproc-per-node={CARDS}', '--max-restarts=0',
             '--rdzv-backend=static', f'--node-rank={RANK}', f'--master-addr={MASTER}',
             '--master-port=29811', str(script)])


def worker():
    import torch
    import torch.distributed as dist

    local = int(os.environ['LOCAL_RANK'])
    torch.cuda.set_device(local)
    expect = json.loads(os.environ['PROFILE'])
    device = torch.cuda.get_device_properties(local)
    if (torch.cuda.device_count() != CARDS or device.name != expect['product']
            or f'{device.major}.{device.minor}' != expect['compute_capability']
            or torch.__version__ != expect['pytorch'] or torch.version.cuda != expect['cuda']):
        raise ValueError('GPU or training image does not match catalog')
    dist.init_process_group('nccl', device_id=torch.device('cuda', local), timeout=timedelta(seconds=65))
    try:
        rank, world = dist.get_rank(), dist.get_world_size()
        if rank != RANK * CARDS + local or world != CARDS * 2:
            raise ValueError('incorrect group')
        for size in [1, 16, 64]:
            data = torch.empty(size * MIB // 4, dtype=torch.float32, device='cuda')
            start, stop = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
            times = []
            for i in range(12):
                data.fill_(rank+1)
                start.record()
                dist.all_reduce(data)
                stop.record()
                stop.synchronize()
                if not (data == world * (world + 1) // 2).all().item():
                    raise ValueError('collective mismatch')
                if i >= 2:
                    times.append(start.elapsed_time(stop))
            if not rank:
                elapsed = statistics.median(times)
                print('NCCL', json.dumps(dict(mib=size, ranks=world, p50_ms=round(elapsed,3),
                    algorithm_gb_s=round(size*MIB/elapsed/1e6,3), nccl=torch.cuda.nccl.version())), flush=True)
        dist.barrier()
        # One atomic write per worker, even when both finish in the same instant.
        os.write(1, f'VERIFIED {rank}\n'.encode('ascii'))
    finally:
        dist.destroy_process_group()


if __name__ == '__main__':
    worker() if 'LOCAL_RANK' in os.environ else node()

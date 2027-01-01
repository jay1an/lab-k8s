"""Steady training and independent NCCL timings, with one device sample per rank."""
import math
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile
import time

import torch
import torch.distributed as dist

from runtime import barrier, check


def clock():
    torch.cuda.synchronize()
    return time.perf_counter()


def net():
    device = Path('/sys/class/net/eth0/statistics')
    return tuple(int((device / name).read_text()) for name in ('tx_bytes', 'rx_bytes'))


def collect(obj):
    if not dist.is_initialized():
        return [obj]
    # Only transmit JSON-serializable measurements between the bound workers.
    import json
    payload = json.dumps(obj, allow_nan=False).encode()
    length = torch.tensor(len(payload), device='cuda')
    dist.all_reduce(length, op=dist.ReduceOp.MAX)
    n = length.item()
    check(n <= 128 * 1024, 'unexpected report size')
    data = torch.tensor(list(payload.ljust(n)), dtype=torch.uint8, device='cuda')
    result = torch.empty(n * dist.get_world_size(), dtype=torch.uint8, device='cuda')
    dist.all_gather_into_tensor(result, data)
    return [json.loads(bytes(row)) for row in result.view(-1, n).cpu().tolist()]


class Window:
    """Exclude loading, validation, checkpoint I/O and the first optimiser steps."""
    def __init__(self, local):
        self.local = local
        self.process = None
        self.smi = None

    def start(self):
        torch.cuda.reset_peak_memory_stats()
        if self.local == 0 and shutil.which('nvidia-smi'):
            self.smi = tempfile.TemporaryFile()
            self.process = subprocess.Popen(
                ['nvidia-smi', '--query-gpu=index,memory.used,utilization.gpu',
                 '--format=csv,noheader,nounits', '--loop-ms=250'],
                stdout=self.smi, stderr=subprocess.DEVNULL,
            )
        barrier()
        clock()
        self.begin = net()
        self.t0 = clock()

    def finish(self):
        elapsed = clock() - self.t0
        tx, rx = [b - a for a, b in zip(self.begin, net())]
        gpu = self.stop()
        return dict(seconds=elapsed, reserved=torch.cuda.max_memory_reserved(),
                    allocated=torch.cuda.max_memory_allocated(), tx=tx, rx=rx, gpu=gpu)

    def stop(self):
        if not self.process:
            return {}
        self.process.terminate()
        self.process.wait(timeout=4)
        self.process = None
        self.smi.seek(0)
        metrics = {}
        for line in self.smi:
            try:
                index, mib, percent = map(int, line.split(b','))
            except ValueError:
                continue
            values = metrics.setdefault(index, [0, []])
            values[0] = max(values[0], mib)
            values[1].append(percent)
        self.smi.close()
        return {key: dict(peak_mib=mib, util_pct=statistics.mean(samples), samples=len(samples))
                for key, (mib, samples) in metrics.items()}


def collective(numel):
    """All-reduce the exact FP32 gradient payload and a larger reference buffer."""
    if not dist.is_initialized():
        return []
    result = []
    for n in (numel, 16 * 1024 * 1024):
        payload = torch.zeros(n, device='cuda')
        payload[0] = 1
        times = []
        for i in range(12):
            barrier()
            t = clock()
            dist.all_reduce(payload)
            dt = clock() - t
            if i >= 3:
                times.append(dt)
        check(payload[0].item() == dist.get_world_size() ** 12, 'collective returned a wrong result')
        durations = [max(group) for group in zip(*collect(times))]
        result.append(dict(bytes=n * payload.element_size(), seconds=durations,
                           median=statistics.median(durations)))
    return result


def summarize(ranks, tokens, width, examples):
    elapsed = max(r['seconds'] for r in ranks)
    steps = [max(batch) for batch in zip(*(r['step_seconds'] for r in ranks))]
    check(all(t > 0 for t in steps) and tokens <= width * examples, 'invalid step data')
    return dict(steps=len(steps), examples=examples, prompt_tokens=tokens,
                seconds=elapsed, median_ms=statistics.median(steps)*1e3,
                p95_ms=sorted(steps)[math.ceil(0.95*len(steps))-1]*1e3,
                examples_per_second=examples / elapsed, tokens_per_second=tokens / elapsed,
                padded_per_second=width * examples / elapsed)

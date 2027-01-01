"""Uploaded by the live QA test to a temporary project on the QA drive."""
import argparse
import csv
from datetime import timedelta
import json
import os
from pathlib import Path

import torch
import torch.distributed as dist
from torch.nn.parallel import DistributedDataParallel


def train(local, args):
    rank = dist.get_rank()
    world = dist.get_world_size()
    assert world == 4 and local == rank % 2 and args.epochs == 20
    assert args.data == '/input' and os.statvfs(args.data).f_flag & os.ST_RDONLY
    slope = int(Path('settings.txt').read_text())
    with (Path(args.data) / 'samples.csv').open() as stream:
        rows = [[float(v) for v in row] for row in csv.reader(stream)]
    assert len(rows) == 8
    x, y = torch.tensor(rows[rank::world], device='cuda').T
    print(f'进程 {rank + 1}/{world}  GPU {local}  只读数据 {x.numel()} 行', flush=True)
    module = torch.nn.Linear(1, 1).cuda()
    with torch.no_grad():
        module.weight.zero_()
        module.bias.zero_()
    model = DistributedDataParallel(module, device_ids=[local])
    optimizer = torch.optim.SGD(model.parameters(), lr=0.35)
    for epoch in range(1, args.epochs + 1):
        optimizer.zero_grad()
        loss = (model(x[:, None]).flatten() - y).square().mean()
        loss.backward()
        optimizer.step()
        if epoch in (1, args.epochs):
            total = loss.detach().clone()
            dist.all_reduce(total)
            if rank == 0:
                print(f'epoch {epoch}/{args.epochs}  loss={total.item() / world:.9f}', flush=True)
    w, b = module.weight.item(), module.bias.item()
    assert abs(w - slope) < 0.001 and abs(b - 3) < 0.001
    dist.barrier()
    if rank == 0:
        Path('outputs').mkdir(exist_ok=True)
        with Path('outputs/score.json').open('x') as result:
            json.dump([w, b], result)
        print('PASS nested entry and external read-only samples', flush=True)
    dist.barrier()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', required=True)
    parser.add_argument('--epochs', type=int, required=True)
    args = parser.parse_args()
    local = int(os.environ['LOCAL_RANK'])
    torch.cuda.set_device(local)
    dist.init_process_group('nccl', device_id=torch.device('cuda', local), timeout=timedelta(seconds=60))
    try:
        train(local, args)
    finally:
        dist.destroy_process_group()


if __name__ == '__main__':
    main()

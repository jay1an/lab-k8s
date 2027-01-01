"""QA only. Finish a four-rank collective, then fail just the second host."""
import argparse
from datetime import timedelta
import os
from pathlib import Path
import time

import torch
import torch.distributed as dist


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', required=True)
    parser.add_argument('--epochs', type=int, required=True)
    args = parser.parse_args()
    assert args.epochs == 20 and args.data == '/input'
    assert os.statvfs(args.data).f_flag & os.ST_RDONLY
    assert len((Path(args.data) / 'samples.csv').read_text().splitlines()) == 8
    local = int(os.environ['LOCAL_RANK'])
    torch.cuda.set_device(local)
    dist.init_process_group('nccl', device_id=torch.device('cuda', local), timeout=timedelta(seconds=45))
    try:
        rank = dist.get_rank()
        assert dist.get_world_size() == 4 and local == rank % 2
        total = torch.tensor(rank, device='cuda')
        dist.all_reduce(total)
        assert total.item() == 6
        print(f'进程 {rank + 1}/4  collective verified', flush=True)
        if rank == 0:
            Path('outputs').mkdir(exist_ok=True)
            with Path('outputs/score.json').open('x') as output:
                output.write('{"sum":6}')
            print('PASS collective before planned failure', flush=True)
        dist.barrier()
    finally:
        dist.destroy_process_group()
    if rank == 2:
        # Allow the controller to collect both rank streams before the fault.
        time.sleep(3)
        print('QA planned worker exit', flush=True)
        raise SystemExit(7)
    # The other host should still be running when the failure is observed.
    # Bound its lifetime even if the controller fails to stop the group.
    time.sleep(25)


if __name__ == '__main__':
    main()

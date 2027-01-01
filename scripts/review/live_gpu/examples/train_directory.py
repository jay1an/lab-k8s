"""QA fixture for Trainer-style directories. Only needs the default PyTorch image."""

import argparse
import csv
import json
import os
from pathlib import Path

import torch

SHARDS = {key: f'pytorch_model-{i:05d}-of-00002.bin' for i, key in enumerate(('weight', 'bias'), 1)}


def save(step, model, optimizer, scheduler, *, incomplete=False):
    folder = Path('outputs') / f'checkpoint-{step}'
    folder.mkdir(parents=True)
    for key, shard in SHARDS.items():
        if not (incomplete and key == 'bias'):
            torch.save({key: model.state_dict()[key]}, folder / shard)
    (folder / 'pytorch_model.bin.index.json').write_text(json.dumps(dict(weight_map=SHARDS)))
    (folder / 'trainer_state.json').write_text(json.dumps(dict(global_step=step)))
    torch.save(optimizer.state_dict(), folder / 'optimizer.pt')
    torch.save(scheduler.state_dict(), folder / 'scheduler.pt')


def restore(folder, model, optimizer, scheduler):
    assert str(folder) == os.environ['LAB_RESUME_CHECKPOINT'] == '/resume/checkpoint-20'
    assert os.statvfs(folder).f_flag & os.ST_RDONLY
    assert json.loads((folder / 'pytorch_model.bin.index.json').read_text())['weight_map'] == SHARDS

    def read(name):
        return torch.load(folder / name, map_location='cpu', weights_only=True)

    model.load_state_dict({key: read(shard)[key] for key, shard in SHARDS.items()})
    optimizer.load_state_dict(read('optimizer.pt'))
    scheduler.load_state_dict(read('scheduler.pt'))
    step = json.loads((folder / 'trainer_state.json').read_text())['global_step']
    assert len(optimizer.state) == 2 and scheduler.last_epoch == step == 20
    return step


def train(args):
    torch.manual_seed(284)
    assert args.epochs == 20 and args.data == Path('/input') and os.statvfs(args.data).f_flag & os.ST_RDONLY
    with (args.data / 'samples.csv').open() as f:
        samples = [[float(v) for v in row] for row in csv.reader(f)]
    x, y = torch.tensor(samples, device='cuda').T
    model = torch.nn.Linear(1, 1).cuda()
    optimizer = torch.optim.SGD(model.parameters(), lr=0.2, momentum=0.4)
    scheduler = torch.optim.lr_scheduler.StepLR(optimizer, 10, 0.9)
    start = restore(args.resume_from_checkpoint, model, optimizer, scheduler) if args.resume_from_checkpoint else 0
    for step in range(start + 1, start + args.epochs + 1):
        optimizer.zero_grad()
        loss = (model(x[:, None]).flatten() - y).square().mean()
        loss.backward()
        optimizer.step()
        scheduler.step()
        if step == 19:
            save(step, model, optimizer, scheduler, incomplete=True)
    save(step, model, optimizer, scheduler)
    assert abs(model.weight.item() - float(Path('settings.txt').read_text())) < .01
    assert abs(model.bias.item() - 3) < .01
    print('PASS QA sharded directory', start + 1, step, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--epochs', type=int, required=True)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--resume_from_checkpoint', type=Path)
    train(parser.parse_args())

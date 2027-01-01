"""门户选“双机 4 张”，运行命令填 python train_fsdp.py。

用 PyTorch 2.7 的 FSDP2 训练小型 Transformer。默认用内置字符序列。
可选 --data /input，从只读目录中的 corpus.txt 取前 64 KiB 作为练习数据。
每 10 轮及结束时原子保存 outputs/last.fsdp.zip。门户点“继续训练”即可接着跑。
只加载本人可信任务的分片，分布式检查点含 Python 序列化的元数据。
"""
import argparse
from contextlib import ExitStack
from datetime import timedelta
import os
from pathlib import Path
import tempfile
from zipfile import ZIP_STORED, ZipFile

import torch
from torch import nn
import torch.distributed as dist
import torch.distributed.checkpoint as dcp
from torch.distributed.checkpoint.state_dict import get_state_dict, set_state_dict
from torch.distributed.fsdp import fully_shard


class TinyTransformer(nn.Module):
    def __init__(self):
        super().__init__()
        self.tokens = nn.Embedding(256, 32)
        self.positions = nn.Embedding(16, 32)
        self.block = nn.TransformerEncoderLayer(32, 4, 64, dropout=0, batch_first=True)
        self.head = nn.Linear(32, 256)

    def forward(self, tokens):
        length = tokens.size(1)
        x = self.tokens(tokens) + self.positions(torch.arange(length, device=tokens.device))
        mask = torch.ones(length, length, dtype=torch.bool, device=x.device).triu(1)
        return self.head(self.block(x, src_mask=mask))


def initialize():
    model = TinyTransformer()
    # 从内到外分片，优化器必须在分片后创建。
    fully_shard(model.block)
    fully_shard(model)
    return model, torch.optim.AdamW(model.parameters(), lr=0.01)


def batch(directory):
    data = b'abcdefghijklmnop'
    if directory:
        with (Path(directory) / 'corpus.txt').open('rb') as source:
            data = source.read(65536)
    if not data:
        raise ValueError('corpus.txt 为空')
    # 取固定大小的一批练习数据，按全局进程号切分。
    size = 8 * dist.get_world_size() * 17
    buf = (data * (1 + size // len(data)))[:size]
    rows = torch.tensor(list(buf), device='cuda').view(-1, 17)
    local = rows[dist.get_rank()::dist.get_world_size()]
    return local[:, :-1], local[:, 1:]


def state(model, optimizer, epoch):
    weights, moments = get_state_dict(model, optimizer)
    return {'model': weights, 'optimizer': moments, 'epoch': torch.tensor(epoch)}


def load(folder, model, optimizer):
    data = state(model, optimizer, 0)
    dcp.load(data, checkpoint_id=folder)
    set_state_dict(model, optimizer, model_state_dict=data['model'], optim_state_dict=data['optimizer'])
    return int(data['epoch'].item())


def resume(path, model, optimizer):
    # 示例很小，每个进程在自己的临时目录还原。只取本例预期的文件，
    # 不把压缩包中的路径交给文件系统，平台本身始终只传递只读文件。
    names = {'.metadata'} | {f'__{i}_0.distcp' for i in range(dist.get_world_size())}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        with ZipFile(path) as saved:
            if len(saved.infolist()) != len(names) or set(saved.namelist()) != names:
                raise ValueError('检查点分片不完整或 GPU 数量不匹配')
            for name in sorted(names):
                info = saved.getinfo(name)
                if info.compress_type != ZIP_STORED or not 0 < info.file_size < 4 << 20:
                    raise ValueError('请使用此示例生成的检查点')
                (folder / name).write_bytes(saved.read(info))
        return load(folder, model, optimizer)


def checkpoint(model, optimizer, epoch):
    # 多机进程共享新任务的项目目录，由全局主进程发布完整检查点。
    with ExitStack() as stack:
        shared = [None]
        if dist.get_rank() == 0:
            Path('outputs').mkdir(exist_ok=True)
            shared[0] = stack.enter_context(tempfile.TemporaryDirectory(dir='outputs'))
        dist.broadcast_object_list(shared, src=0)
        folder = Path(shared[0]) / 'checkpoint'
        dcp.save(state(model, optimizer, epoch), checkpoint_id=folder)

        # 在全新的模型和优化器上演练恢复。检查每个进程的本地权重和动量。
        restored, opt = initialize()
        if load(folder, restored, opt) != epoch:
            raise ValueError('恢复的轮次不一致')
        for a, b in zip(model.parameters(), restored.parameters(), strict=True):
            torch.testing.assert_close(a.to_local(), b.to_local(), rtol=0, atol=0)
            for name in ('exp_avg', 'exp_avg_sq'):
                x = optimizer.state[a][name].to_local()
                y = opt.state[b][name].to_local()
                torch.testing.assert_close(x, y, rtol=0, atol=0)
            assert opt.state[b]['step'].item() == epoch
        dist.barrier()
        if dist.get_rank() == 0:
            # 将隐藏的 .metadata 和所有分片打在一起，便于从网盘完整下载。
            pending = folder.parent / 'checkpoint.tmp'
            with ZipFile(pending, 'x') as archive:
                for part in sorted(folder.iterdir()):
                    archive.write(part, part.name)
            target = Path('outputs/last.fsdp.zip')
            pending.replace(target)
            print('所有分片恢复校验通过', target, flush=True)
        dist.barrier()


def train(args):
    torch.manual_seed(72)
    rank, world = dist.get_rank(), dist.get_world_size()
    model, optimizer = initialize()
    total = sum(p.numel() for p in model.parameters())
    local = sum(p.to_local().numel() for p in model.parameters())
    print(f'进程 {rank + 1}/{world}  本地参数 {local}/{total}', flush=True)
    x, y = batch(args.data)
    start = resume(args.resume, model, optimizer) if args.resume else 0
    if args.resume and rank == 0:
        print(f'已恢复第 {start} 轮，从第 {start + 1} 轮继续', flush=True)
    end = start + args.epochs
    for epoch in range(start + 1, end + 1):
        optimizer.zero_grad()
        loss = nn.functional.cross_entropy(model(x).transpose(1, 2), y)
        loss.backward()
        optimizer.step()
        if epoch in (start + 1, end) or epoch % 5 == 0:
            mean = loss.detach().clone()
            dist.all_reduce(mean)
            if rank == 0:
                print(f'epoch {epoch}/{end}  loss={mean.item() / world:.6f}', flush=True)
        if epoch % 10 == 0 or epoch == end:
            checkpoint(model, optimizer, epoch)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--epochs', type=int, default=20)
    parser.add_argument('--data', type=Path)
    parser.add_argument('--resume', type=Path, help='本例生成的 last.fsdp.zip')
    args = parser.parse_args()
    if int(os.environ.get('WORLD_SIZE', '1')) < 2 or args.epochs < 1:
        parser.error('请选择多卡和 torchrun，训练轮数至少为 1。')
    gpu = int(os.environ['LOCAL_RANK'])
    torch.cuda.set_device(gpu)
    dist.init_process_group('nccl', device_id=torch.device('cuda', gpu), timeout=timedelta(seconds=90))
    try:
        train(args)
    finally:
        dist.destroy_process_group()

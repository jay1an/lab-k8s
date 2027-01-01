"""在门户选择多卡和 torchrun，运行命令填 python train_ddp.py。"""

import argparse
import os
from datetime import timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

import torch
import torch.distributed as dist
from torch import nn
from torch.nn.parallel import DistributedDataParallel


def train(resume=None):
    if "LOCAL_RANK" not in os.environ or int(os.environ.get("WORLD_SIZE", 1)) < 2:
        raise SystemExit("请在训练资源中选择多张卡和 torchrun。")
    rank = int(os.environ["LOCAL_RANK"])
    torch.cuda.set_device(rank)
    dist.init_process_group("nccl", device_id=torch.device("cuda", rank), timeout=timedelta(seconds=60))
    try:
        world = dist.get_world_size()
        print(f"进程 {dist.get_rank() + 1}/{world}  GPU {rank}  {torch.cuda.get_device_name(rank)}", flush=True)
        torch.manual_seed(72)
        # 每个进程取不同样本。自己的数据集可改用 DistributedSampler。
        x = torch.linspace(-1, 1, 1024, device="cuda")[dist.get_rank()::world].reshape(-1, 1)
        y = 3 * x + 2
        model = DistributedDataParallel(nn.Linear(1, 1).cuda(), device_ids=[rank])
        optimizer = torch.optim.SGD(model.parameters(), lr=0.3)
        # 示例使用固定样本。随机采样的项目还应保存随机数状态和数据进度。
        outputs = Path("outputs")
        if dist.get_rank() == 0:
            outputs.mkdir(exist_ok=True)
        start = 0
        if resume:
            state = torch.load(resume, map_location="cpu", weights_only=True)
            if state["world"] != world:
                raise ValueError("需要使用上次的 GPU 数量")
            model.module.load_state_dict(state["model"])
            optimizer.load_state_dict(state["optimizer"])
            start = state["epoch"]
            if dist.get_rank() == 0:
                print(f"已恢复第 {start} 轮，从第 {start + 1} 轮继续", flush=True)

        for epoch in range(start + 1, start + 20 + 1):
            optimizer.zero_grad()
            loss = nn.functional.mse_loss(model(x), y)
            loss.backward()  # DDP 在这里同步梯度
            optimizer.step()
            if epoch == start + 1 or epoch == start + 20 or epoch % 5 == 0:
                total = loss.detach().clone()
                dist.all_reduce(total)
                if dist.get_rank() == 0:
                    print(f"epoch {epoch}/{start + 20}  loss={total.item() / world:.6f}", flush=True)
                    # 完整写入后再替换，避免中断留下半个断点。
                    with NamedTemporaryFile(dir=outputs, delete=False) as tmp:
                        torch.save({"epoch": epoch, "world": world, "model": model.module.state_dict(),
                                    "optimizer": optimizer.state_dict()}, tmp)
                    Path(tmp.name).replace(outputs / "last.ckpt")

        # 只让一个进程保存，去掉 DDP 包装，方便单卡或 CPU 加载。
        if dist.get_rank() == 0:
            with NamedTemporaryFile(dir=outputs, prefix="ddp-", suffix=".pt", delete=False) as out:
                torch.save(model.module.cpu().state_dict(), out)
            print("模型权重", outputs / Path(out.name).name)
        dist.barrier()
    finally:
        dist.destroy_process_group()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--resume", type=Path, help="从上一次的 last.ckpt 继续")
    train(parser.parse_args().resume)

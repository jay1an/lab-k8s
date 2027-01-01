"""第一次 PyTorch 训练。在项目目录运行 python train.py --epochs 20。"""

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile

import torch
from torch import nn


def train(epochs: int, resume: Path | None = None) -> None:
    # 在本地生成样本，目标是从数据学出斜率 3 和截距 2。
    torch.manual_seed(71)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print("训练设备", torch.cuda.get_device_name() if device.type == "cuda" else "CPU", flush=True)
    features = torch.linspace(-1, 1, 1024, device=device).reshape(-1, 1)
    targets = 3 * features + 2

    model = nn.Linear(1, 1).to(device)
    optimizer = torch.optim.SGD(model.parameters(), lr=0.3)
    # 示例使用固定样本。随机采样的项目还应保存随机数状态和数据进度。
    outputs = Path("outputs")
    outputs.mkdir(exist_ok=True)
    start = 0
    if resume:
        state = torch.load(resume, map_location="cpu", weights_only=True)
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        start = state["epoch"]
        print(f"已恢复第 {start} 轮，从第 {start + 1} 轮继续", flush=True)

    for epoch in range(start + 1, start + epochs + 1):
        optimizer.zero_grad()
        loss = nn.functional.mse_loss(model(features), targets)
        loss.backward()
        optimizer.step()
        if epoch == start + 1 or epoch == start + epochs or epoch % 5 == 0:
            print(f"epoch {epoch}/{start + epochs}  loss={loss.item():.6f}", flush=True)
            # 完整写入后再替换，避免中断留下半个断点。
            with NamedTemporaryFile(dir=outputs, delete=False) as tmp:
                torch.save({"epoch": epoch, "model": model.state_dict(),
                            "optimizer": optimizer.state_dict()}, tmp)
            Path(tmp.name).replace(outputs / "last.ckpt")

    print(f"学到的直线  y = {model.weight.item():.3f}x + {model.bias.item():.3f}")
    # 每次写入新文件，保留之前的权重。保存到 CPU，方便换台电脑加载。
    with NamedTemporaryFile(dir=outputs, prefix="linear-", suffix=".pt", delete=False) as out:
        torch.save(model.cpu().state_dict(), out)
    print("模型权重", outputs / Path(out.name).name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="用 PyTorch 学习一条直线")
    parser.add_argument("--epochs", type=int, default=20, help="训练轮数")
    parser.add_argument("--resume", type=Path, help="从上一次的 last.ckpt 继续")
    args = parser.parse_args()
    if args.epochs < 1:
        parser.error("--epochs 需要正整数")
    train(args.epochs, args.resume)

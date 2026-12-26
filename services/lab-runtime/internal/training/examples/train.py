"""第一次 PyTorch 训练。在项目目录运行 python train.py --epochs 20。"""

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile

import torch
from torch import nn


def train(epochs: int) -> None:
    # 在本地生成样本，目标是从数据学出斜率 3 和截距 2。
    torch.manual_seed(71)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print("训练设备", torch.cuda.get_device_name() if device.type == "cuda" else "CPU", flush=True)
    features = torch.linspace(-1, 1, 1024, device=device).reshape(-1, 1)
    targets = 3 * features + 2

    model = nn.Linear(1, 1).to(device)
    optimizer = torch.optim.SGD(model.parameters(), lr=0.3)
    for epoch in range(1, epochs + 1):
        optimizer.zero_grad()
        loss = nn.functional.mse_loss(model(features), targets)
        loss.backward()
        optimizer.step()
        if epoch == 1 or epoch == epochs or epoch % 5 == 0:
            print(f"epoch {epoch}/{epochs}  loss={loss.item():.6f}", flush=True)

    print(f"学到的直线  y = {model.weight.item():.3f}x + {model.bias.item():.3f}")
    # 每次写入新文件，保留之前的权重。保存到 CPU，方便换台电脑加载。
    outputs = Path("outputs")
    outputs.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=outputs, prefix="linear-", suffix=".pt", delete=False) as out:
        torch.save(model.cpu().state_dict(), out)
    print("模型权重", outputs / Path(out.name).name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="用 PyTorch 学习一条直线")
    parser.add_argument("--epochs", type=int, default=20, help="训练轮数")
    args = parser.parse_args()
    if args.epochs < 1:
        parser.error("--epochs 需要正整数")
    train(args.epochs)

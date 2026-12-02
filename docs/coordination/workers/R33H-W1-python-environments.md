# 原 W1 R33H：已定位两个 Python 环境，完成现有镜像

沿用原 W1 会话/分支，接 f38ac4f，不新增 worker。不重下载、不重组整个基座、不导出旧坏 OCI。W3 已通过合流，最后等你的镜像。

统筹在**提交后的同一 lab.local/gpu-dev:r33g**、UID31011、rootless overlay 缓存中实际验证：

- `/opt/py313/bin/python3` 是 Python3.13.18，torch2.7.1+cu128/CUDA12.8 可导入，缺 Jupyter；
- `/opt/jupyterlab/bin/python` 是 Python3.13.5，JupyterLab4.6.6 可导入，缺 torch；
- Torch 文件没有在 commit 后消失。用 Jupyter 解释器先执行 `site.addsitedir('/opt/py313/lib/python3.13/site-packages')`，再 `import torch,jupyterlab,curses` 已真实通过。证据中央 `target/review-r33g-image/combined-import.json`。这只是诊断，尚未安装修复。

据此做最小离线修复：可在 Jupyter venv 内正确配置包路径（如 `.pth`），或离线安装已有 wheel。默认 shell Python 与 Notebook kernel 必须都能加载 Torch；不能只在 smoke 临时加 sys.path。模板固定用 `/opt/jupyterlab/bin/python -m jupyterlab`，登录 PATH 也优先该 venv，单纯把 `/opt/py313/bin` 放到镜像 PATH 前面不足以修复。

继续原 R33G 完成标准，不重开范围：

1. 同一最终镜像，两身份31011/31012，实际默认 Python、Jupyter Python、Notebook kernel均能加载 Torch；无GPU只能报告 unavailable，不能算 CUDA 运算通过。
2. 用模板真实 tini/NSS/ensure-dev/短用户名和可写 Home 入口，验证非 root、只读根运行。
3. **实际启动** Jupyter 的测试 base_url，等待就绪后 HTTP `/api/status`、`/lab` 成功，code-server health 成功；看失败进程日志定位，不能以HTTP000作为完成。只启动本次回环端口，结束 terminate/wait，必要 kill/wait。
4. build.sh 收齐 canonical monitor/status 输入，明确实际 overlay store、`--pull=never`、失败时清理本次容器；交可执行 smoke/gpu-smoke。缓存默认 store 是 `/home/jay1an/.local/share/containers/storage`，不要混用旧 R31 VFS store。

通过后只另名导出一个新 OCI，交给 W3 完整 image ref、环境ID、包路径和可重复 smoke 命令；不要先交“工作完成”再列上述未完成项。无GPU的实卡分支留联合现场，但脚本必须交付。

原 R33G 的权限/下载约束保持：无 root/节点导入/集群/用户文件/Secret/库/NAS/Tailscale写，不代改 W3；无全SHA/旧矩阵。本地提交，报告 `docs/reports/W1-R33H.md`，不 push。

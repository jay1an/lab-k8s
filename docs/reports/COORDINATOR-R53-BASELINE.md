# R53 环境管理现场基线

2026-12-21，中央 a48faac7。用户要求把安装、持久化、选基础镜像做成默认可用的功能。门户不要用说明文字弥补产品缺口，后续改版删除重复提示、内部术语和无关信息。

## 现场结果

- 正式 Coder 创建参数 environment 不可变。lab-cpu-small 默认 cpu-dev-diagnostics-r26（9dac2333，Jupyter 开启），另有 cpu-vscode-web-v4-145-2（8b4e536d，Jupyter 关闭）。lab-gpu-t4 仅 gpu-t4-pytorch-r33（c6520313，Jupyter 开启，R52 实测 PyTorch 2.7.1+cu128、CUDA 12.8）。模板中的 image_catalog 以摘要固定。门户的 GPU 环境响应仍有两个历史版本指向同一个值。未实测第二个 CPU 镜像的 Python 组件。
- R44 验收成员默认 CPU 终端的 python、python3 是 /opt/jupyterlab/bin 下 Python 3.13.5，python -m pip 报 No module named pip，独立 pip 指向 /usr/bin/pip。python -m venv 可以创建带 pip 25.1.1 的环境，但基础解释器在 /usr，不能假设新环境自动继承 Jupyter 虚拟环境。jupyter 命令直接启动 Lab。默认出网策略下公有源 pip 下载失败，未开放出网。Cloud /exchange 可用。
- 用既有离线包 mpmath 1.4.1 从 Nextcloud DAV 上传，官方 Coder 网页终端 PTY 创建 Home 下的私有环境，通过 --no-index --find-links 安装。按本次 CPU 镜像实际 ipykernel 目录补充后置搜索路径，使用隔离 kernelspec 和 jupyter_client 执行真实单元。停止后普通启动，确认 Pod UID 更新，在新进程检查包路径、版本和计算结果，终端与内核均通过。删除本次样本及环境并停机。直接按文件路径安装会让 pip freeze 输出临时直链，改为按包名版本从本地目录安装后验证输出 mpmath==1.4.1。
- QA 入口 scripts/review/r53/verify.py。仅对已启动的 R44 CPU 验收工作区依次 seed、install、verify。install 会停机，verify 会启动、检查、清理、停机。测试目录随每轮随机生成。只证明受控实验路径，尚未发布自动激活或依赖源。不能把 CPU 的路径直接套到 GPU。

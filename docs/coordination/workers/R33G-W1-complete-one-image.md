# 原 W1 R33G：同一镜像同时通过，不再交未完成组装

沿用原 W1 会话、工作树/分支，起点 b28fb92。读中央 `docs/reports/COORDINATOR-R33F-REVIEW.md`。这是原 R33F 任务续做，不新增功能；W2 已通过，W3 正在收尾校验器，最终只等你的可用镜像。

你报告 r33 torch 可用/Jupyter坏、r33f Jupyter可用/torch丢失，说明交付仍未完成。请持续执行直到**一个最终镜像**通过以下入口；若确实缺外部输入，列出具体缺的缓存包/系统库/工具及已尝试结果，不能将中间失败记录称作任务完成。

## 收敛实现

- 优先保留已经正常运行的 CPU 基座/Jupyter Python，在其真实 `/opt/jupyterlab/bin/python` 环境中，用已有 wheelhouse **离线**安装 torch/CUDA 依赖，让普通 Python 与 Notebook 的解释器/包来源对齐。不要再靠轮流替换整棵 `/opt/python`、`/opt/py313` 修好一个弄坏另一个；如采用其它方案，须实际证明同一环境可用。
- 如缓存缺某 wheel，先明确列缺项，不重下整个基座、不升级全工具、不做镜像瘦身。本轮仍缓存优先；新下载仅必要缺项、唯一队列总5MB/s、大陆可信源优先，代理最后。
- build.sh 要固定实际本轮缓存/工具参数，`--pull=never`，缺输入立即停止。monitor/status 从已接受 canonical 路径明确取入构建上下文；当前同目录文件不存在不能继续依赖。失败/信号也只回收本次 buildah 容器及自有临时目录，不扫删共享容器/镜像。
- 有且只有一个清楚的可重建入口；旧不一致 Dockerfile 必须同步或明确废弃，别让两个入口构建不同镜像。

## 完成标准

同一最终镜像、UID/GID31011及31012、自有 Home，实际通过：

1. `/opt/jupyterlab/bin/python -c 'import torch, jupyterlab, curses'`，记录 Python/torch/CUDA 版本、实际模块路径；普通 python 与 Notebook kernel 不得选到缺 torch 的环境。
2. `/usr/bin/tini`、bash、nss_wrapper、模板 passwd/group/LD_PRELOAD→ensure-dev 前置，正确解析短用户名、Home/dev可写；不能借宿主包。
3. Jupyter 使用真实模板路径/测试 base_url 启动，loopback 对应 `/api/status` 和 `/lab` 正常；code-server HTTP health 正常。检查完成关闭本次子进程并 wait。
4. 非 root/只读根下监控及入口可运行，状态/cache进明确可写目录。交可执行 smoke 与 GPU smoke；没有GPU时明确 unavailable/非成功，不冒充 CUDA 运算通过。有卡分支必须做小张量 CUDA 运算同步读回。

这些检查都通过后才 commit 标记候选可用，并另名导出新 OCI（保旧包），给完整 manifest 镜像引用、环境ID、路径和 smoke 命令供 W3。只做必要版本标识，无全 SHA/旧矩阵。

无 root/真实用户/Secret/库/节点/集群/NAS/Pod/导入/部署/Tailscale，不代改 W3。报告 `docs/reports/W1-R33G.md`，本地提交，不 push。无需新 worker/代理或自动联系会话。

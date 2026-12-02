# 原 W1 R33：最小 T4 GPU 开发环境

沿用原 W1 会话/工作树/分支，不新 worker/代理或自动联系其它会话。先读中央 `/home/jay1an/coder/development/docs/coordination/R33-GPU-PILOT.md`、`docs/reports/COORDINATOR-R32H-LIVE.md`。中央基线 `4a337f6`；你此前 R32G 已验收，不再返工监控。

**可与 W2/W3 同时开始。** 只负责 GPU 镜像/配方/最小 smoke，W3 最终登记消费你的真实候选。不要全量 merge 中央历史或重置本树；缺少当前依赖时先读中央对应文件，仅补本任务必要前置。

## 交付

- 先盘点你自己的既有 CUDA/CPU 诊断 OCI、Python wheel 和离线缓存，说明能直接复用什么；旧 CUDA base 不是完整 GPU 工作区。现有现场是 T4，历史驱动 580.178.04/15360MiB，联合前由统筹刷新。
- 选一个可验证的 T4 CUDA/PyTorch 运行环境，核对官方驱动/架构/Python wheel 支持并列主来源链接；不盲目取 latest。先追求实际能用，不要求先做完整 devel/nvcc 或升级全部 AI 工具。优先扩展现有可用 CPU 开发环境，避免直接跨发行版搬整套 Python/venv 导致 ABI 问题。
- 在 `deploy/workspace-images/gpu-dev/` 交配方、受控构建和 smoke；必要时更新本目录已有版本元数据中 GPU 状态，别将候选/无卡环境写成 verified。已有 VS Code/Jupyter/终端与 workspace-status 安装所需 Python/curses/nss_wrapper 等接口不能丢；保现有 CPU 镜像。
- 非 root、只读根测试可实跑的启动/版本检查；缓存和用户状态写 Home/明确临时目录，不把凭据写镜像。交真实 OCI 候选/路径及环境 id、镜像引用、Python/CUDA/torch/入口文件清单；只保必需镜像版本标识，不做全 SHA 审计。
- 交小型 GPU smoke：记录被分配卡数/型号、torch CUDA 可用性及小张量计算同步读回。你本机没有 GPU 时明确 blocked/unavailable，不能凭 nvidia-smi/编译成功假称实卡通过，实卡由统筹联合执行。

## 下载和边界

只允许你作为本轮唯一下载者：先缓存，再可信的大陆镜像/官方可直连来源，最后才用 `10.0.0.180:7890`。共享 `target/image-download.lock`，总下载速度不超过 5 MB/s；所有 OCI 层/npm/pip 子下载都受限，不绕过限速。只补本次 GPU 必需资产，其他 worker 不下载。

无 sudo/root、真实账号/Secret/库/节点/集群/NAS/用户 Pod 操作，不导入节点或部署，不改 W2/W3/W4 目录，不安装 Tailscale。不重测旧存储矩阵。

先交环境/入口最小清单和小提交给统筹供 W3 消费，再完善候选。报告 `docs/reports/W1-R33.md`，列可运行结果、缺项与未验 GPU 边界；本地提交，不 push。

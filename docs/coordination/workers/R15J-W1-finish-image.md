# 原W1：续做实际cpu-dev镜像，独立于CPU退账主线

沿用原工作树/分支，合中央 `coordination-round15h-handoff-review-v1`，保留已有工件和下载缓存。已读a3d8c6a与W1-R15G：Node24和基础OCI已备好，尚无完整Agent闭包/cpu-dev OCI，不能当成镜像任务完成。

现在可与W2/W3同时工作，不等GPU接口，也不阻塞统筹用旧缓存镜像验证CPU。已有下载授权继续有效：Mac `10.0.0.180:7890`，所有下载总计≤5,000,000B/s，唯一队列。统一锁用绝对路径 `/home/jay1an/coder/development/target/image-download.lock`，避免不同worktree各拿自己的相对锁。

1. 检查已有闭包/缓存，保留可复用下载，优先只取linux/amd64和真实必要依赖。查清dsh的大包是否属于必需或其他平台可选payload；不能盲删必需依赖、吞安装错误或移除用户要求的工具。
2. 继续完成固定版本Codex、Claude Code、DeepSeek Harness Linux全部安装，再补齐Python、VS Code server、JupyterLab入口和Node24。已授权普通用户隔离构建，不需要因“本轮18分钟”就等用户再批准下载；真实网络/磁盘阻塞则给准确缺项与可续跑状态。
3. 产出实际本地cpu-dev OCI，断网/只读根/空Home/UID10000与10001的针对性smoke，给出实际工具版本和失败日志。工具预装不等于已登录模型，真实密钥不进镜像。
4. 个人配置/venv/文件持久化与工具不可变目录按原方案；Codex本地SQLite/NFS并发策略说明实际实现与后验边界，不把未测跨节点并发宣称通过。Registry/NAS正式接入和GPU镜像不作为先完成cpu-dev的等待项。

交本地OCI路径、配方及 `W1-R15J.md`，不重做全包SHA/旧存储验收；不导入节点、不改NFS/集群/网关/root。统筹验收后再统一安排环境目录接入。CUDA/PyTorch系列排在首个完整cpu-dev之后，避免同时开多条大下载队列。

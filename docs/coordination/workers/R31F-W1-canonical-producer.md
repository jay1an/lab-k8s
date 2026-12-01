# 原W1 R31F：采样契约和实际计时

沿用原树/分支，仅修本轮范围，保留并行改动，不新开worker/自动发消息。先读 docs/reports/COORDINATOR-R31-REVIEW.md 和 docs/coordination/R31F-SHARED-CONTRACT.md。中央R31未合流/未上线，现网仍R30K；用户B一个工作区正在运行，不得为了验证启停/重建它、操作真实库/Secret/个人文件/NAS。原单项测试已过，不重跑历史全矩阵/全量SHA，不root/部署/下载新镜像。复现脚本位于中央 /home/jay1an/coder/development/scripts/review/；在中央运行或使用绝对路径，可用--w1/--w2/--w3/--w4指定工作树（producer-boundaries用--source）。修订及报告做本地Git提交，不推main。

1. 以统筹R31F-SHARED-CONTRACT和W2 /home/jay1an/coder/worktrees/w2-round6-auth-evidence/contracts/r31/HANDOFF.md为固定边界，先与W2的小增量对齐GPU状态：metadata owner_id/workspace_id在顶层，CPU limit_vcpu/usage_vcpu/usage_percent_of_limit，memory used_bytes/limit_bytes/includes_cache；gpus保持数组，新增gpus_status明确none/fresh/unavailable/mismatch（输出API可映射状态），disk必须有used_bytes和volume。不要继续交identity嵌套、cpu.cores/usage嵌套、字符串MiB或gpus对象，与W2真实解码器直接对不上。NVIDIA显存MiB转换为bytes；缺失/N/A独立unknown，不能伪造0。volume由W3固定WORKSPACE_HOME_VOLUME注入；同步文档和CLI调用示例。
2. CPU差分除以实际monotonic经过时间，不能除传入interval。中央把sleep延迟至0.2s后，实际0.099vCPU却报2.0vCPU。计数重置仍unknown，短窗口突发不靠clamp掩盖错误。非法cpu.max='malformed'当前返回unlimited，应unknown；合法max才unlimited。
3. GPU子进程15s超过W3 metadata10s会拖垮整条采样。设有界短预算，GPU慢/坏保留CPU/内存/disk各自状态；0GPU与缺工具/异常明确区分。不要增加宿主设备访问或硬编码all。文本输出也应能读到GPU UUID/型号/显存已用/总量、Home总/已用/可用，而不是只有状态计数。

复现：python3 scripts/review/r31-producer-boundaries.py --source <你的树>（三项当前失败，判据不变）；中央r31-review.py的真实producer→Policy链也会复验。补你自己的小测试，不修改中央判据使错误变绿。
先交修订ref和固定JSON样例供W2/W3消费，更新docs/reports/W1-R31F.md。W3只有最终复制模板脚本要等你，其它任务不等。

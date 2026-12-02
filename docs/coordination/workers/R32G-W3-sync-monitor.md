# 原 W3 R32G：等待 W1 后只同步监控成品

**本提示词在 W1 R32G 交付后再发送，不需要现在并行做。** 沿用原 W3 会话/分支/工作树，起点 3cdf125/5caea28。

统筹已通过你本轮真实脚本安装、0755、profile 和镜像 PATH 复核；不返工。仅 W1 监控布局有第二张 GPU 被进程表覆盖、4 行 PTY 崩溃两项，中央报告为 `docs/reports/COORDINATOR-R32F-REVIEW.md`。

读 W1 原工作树 `docs/reports/W1-R32G.md` 取得实际小提交/文件清单，同步全部成品到模板 scripts，保 canonical 与副本逐字一致，不自行修改 W1 工具。实跑真实 Terraform 生成脚本→自有临时目录安装→登录/nonlogin JSON 与 PTY 默认 TUI/q 退出，确认两处布局修订被实际安装。

中央 `scripts/review/r32-monitor-review.py --w1 <W1树> --w3 <本树>` 已有 10 个定向目标，不重跑旧矩阵/SHA，不动运行 Pod/profile/Home、数据库/Secret/NAS/网关/集群或镜像缓存，不 root/下载/部署/push。

本地小提交和 `docs/reports/W3-R32G.md` 列消费的 W1 ref、实际结果与未验现场边界；之后交统筹合流，再给原 W5 短验，无需新增 worker。

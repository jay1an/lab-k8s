# 发给 W2 · R41 停止后显示临时卡已释放

沿用 W2 原工作树，以生产已发布的 `86bddf1` 为固定基线。生产试点已验证到期只停借卡工作区且 GPU 确实归还。复现证据在中央 `target/prepare-r41-86bddf1.zWQWSb7z/checks/live-expiry.json` 和 `live-post-trial.json`。停机后成员工作区列表返回 200，但该工作区遗漏 `extra_state`。Policy 核验已确认账本释放。

检查 `services/lab-policy/internal/httpapi/resources.go` 中 Coder 最新 build 与已登记启动绑定的核对。Coder stop build 有新的 ID，而该构建所停止的启动绑定与已释放预留仍以启动 build 记录。对可信同 owner、同 workspace、已确认停止且明确归属于被停止启动构建的历史，只读返回安全的 `extra_state=released`。使用官方 Coder 可核验构建历史和 Policy 的匹配预留。保持运行中或新启动的工作区只读取当前构建的资源证据。对于新构建失败、跨账号、历史不完整及不匹配的绑定保持未知。范围只涉及成员工作区列表读路径，保持停止、账本释放和授权行为。

覆盖反例为 A 同账号仍运行、B 的新 stop build ID 与旧 start ID 不同且已经 RELEASED、B 重新启动、跨账号绑定、无可信停止历史。用隔离 PostgreSQL 与真实 HTTP handler 验证。提交代码和报告，并记录用例命令与返回字段。由统筹合流复测，现网变更另行执行。

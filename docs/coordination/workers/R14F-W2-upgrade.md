# 原W2：仅补旧pending Home升级语义

沿用原分支/树，安全合入 `coordination-round14-review-v1`。149项独立PG回归已过，配额任务主流程保留，不重写；读 `docs/reports/COORDINATOR-R14.md`。

中央 `internal/httpapi/coordinator_r14_legacy_test.go` 已失败：当前线上就有pre-R14 PROVISIONING记录，hard_limit_bytes是当时保存的目标100Gi，enforce=unknown、没有UID/GID/project/volume，真正pending task还在。升级只加列，GET /me仍把这100Gi说成configured/实际配额。

用范围明确、可审阅的迁移/兼容处理这些**确定没有实际落实证据**的旧目标值，使actual quota为null/unconfigured；原预算、pending任务ID/target/租约/身份记录及所有数据保留。已验证READY或已知身份/硬配额的记录不能一概清空。别只在前端遮住：后端也不能把未建Home误当已有Home而生成resize。

让中央升级回归通过，补一个已有实际Home在调整中不被误清的正对照。失败重试/报告fencing保留；不改W1/W3/W4范围。用独立随机库/自己schema做验证，不读live私密、不连候选真实库、不sudo/集群写，不重做身份或整个旧矩阵。

交 `docs/reports/W2-R14F.md` 与具体迁移语义/回退说明，保持public v1.1形状，统筹来执行真实升级。

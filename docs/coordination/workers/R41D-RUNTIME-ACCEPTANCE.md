# R41D · 基础 GPU 准入与到期停止复测

2026-12-08（新加坡时间）。中央基线 `cf91b9a`。已审查 W2 `f6e94bc`、W3 `c803ddc`、W4 `9fb69e3`。真实 Policy HTTP 复测证实日常成员能提交额外申请（201），标准和高级占用分别核验，Runtime 能消费真实停止决定并对指定工作区发出一次停止。部分批准、重叠拒绝、过期配额和 R40 列表回归保持通过。门户类型检查及 15 个定向用例通过。

| 新复现 | 实际结果 |
| --- | --- |
| 普通成员基础 1，使用该卡启动，尚无额外授权 | Coder 获得预留与绑定，Runtime 的 Kubernetes 准入仍返回 `APPROVAL_REQUIRED`。 |
| 普通成员基础 1，存在已过期的 R40 批准记录 | Coder 构建直接返回 `GRANT_EXPIRED`，基础额度失效。 |
| 批额外 2，一个工作区实际借用 1 | 该工作区的 `extra_gpu_cards` 显示 2。 |
| Runtime 核验响应只有 `{"action":"stop"}` | 错误发起一次停止。完整真实响应的一次停止正例已通过。 |

证据与可复跑探针在 `/home/jay1an/coder/development/target/review-r41-coordinator`。重点是 `w2-r41c-workspace.log`、`w3-r41c-review.log`、`r41c-base-runtime_test.go`、`r41c-runtime-wire_test.go`。两个 `r41c-policy-*.json` 来自本次隔离 Policy HTTP。

## W2 · 确保基础卡实际能启动

原工作树 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`，从 `7a90d4a` 继续。将基础资格贯穿构建申请、可信绑定和 Kubernetes 准入，复用同一池的账本和权限口径。普通成员基础 1，零使用、无授权可完成两个准入检查。过期的旧 R40 授权不阻断基础使用。基础 0 或占满且额外授权无效时仍拒绝。保留 owner/build/reservation/模板/型号的校验。

持久记录构建实际借用了几张，工作区读回按当前构建归属，早期记录没有证据时用未知。验证基础 1 已占 1、额外批 2、两个新工作区各占 1 时每个显示额外 1。按同一模型检查借用部分进入到期核验。给 W4 真实成功响应及关闭自动停止时的准确状态。保留已通过的新申请与同池核验。更新 `docs/reports/W2-R41.md` 并给准确提交。

## W3 · 完整核验才可停止

原工作树 `/home/jay1an/coder/worktrees/w3-round6-joint`，从 `3e8df5f` 继续。保留已通过的真实 HTTP 路由。要求 `stop` 决策带齐并对应候选的 owner/workspace/build/reservation/grant/namespace/spec_revision/expiry，额外依赖为真。缺字段、任一关键身份不匹配、截止时间不一致或已续期时产生 0 次停止调用。已确认的最新构建也须对应。覆盖完整真实响应一次、单独 action 零次。在隔离环境保留已提交停止后的观测与重试证据。自动停机仍默认关闭，续期尚无完整写入链路时报告该限制。更新 `docs/reports/W3-R41C.md` 并给准确提交。

**W2、W3 可并行修复。** W4 页面行为已过定向复测，可等 W2 准确字段再核对实际响应。W5 等统筹固定合流，验收需贯通「基础工作区实际准入 → 临时卡工作区准入 → 只回收后者」。本轮使用隔离环境，生产继续运行 R40。

## 最新复核

W2 `c74f396` 的基础卡构建及 Kubernetes 准入、已过期的 R40 批准记录两项均复测通过。下列两个探针仍失败。证据为 `target/review-r41-coordinator/w2-r41d-review.log`。

- 账号基础 1 已占 1、获批额外 2，两个工作区各借 1。第一个记录借 1，第二个错误记录借 2。每笔预留只记本次借用。按「本次卡数减该池当前剩余基础卡数，下限为 0」计算，并保证借用量不超过该构建卡数。
- 标准基础 1 已空、同一成员另有高级工作区运行，单卡标准临时工作区到期仍被判定停止。总需求从预留的 GPU 总量读取一次。借用张数独立参与判定，不能加到总需求里。复跑 `r41d-policy-wire_test.go` 的同池被占与基础可容纳两个对照。

W3 原工作树与本机 Git 引用仍以报告 `3e8df5f`、产品 `c803ddc` 为最新到期代码。本次重跑缺身份的 `{"action":"stop"}` 仍发起停止调用。继续使用上方 W3 原任务及 `w3-r41d-review.log`。W4 已有字段消费测试，这轮无需返工。

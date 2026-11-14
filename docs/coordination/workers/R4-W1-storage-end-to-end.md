# W1：接管存储后台与执行器，关闭两个已复现失败

你负责存储。R3 执行器 37 项、原存储 55 项测试通过，代码保留。本轮从 `/home/jay1an/coder/development` 的 `coordination-round4-v1` 在独立 worktree 建 `worker/w1-round4`，不覆盖旧分支或未提交工作。不要拆代理。

先读 `AGENTS.md`、`docs/reports/COORDINATOR-R3.md`、`contracts/R4-EVIDENCE.md`、`contracts/storage-wire.v1.1.schema.json` 和 root 执行边界。

## 扩展后的独占范围

原 `services/lab-storage/`、`scripts/storage/`、对应 `deploy/storage/`；新增：

- `services/lab-policy/internal/store/storage_tasks.go`
- `services/lab-policy/internal/model/storage_tasks.go`
- `services/lab-policy/internal/httpapi/storage.go`
- 新测试 `storage_*_test.go`，新迁移固定 `migrations/0004_storage_tasks.sql`
- 报告 `docs/reports/W1-R4.md`

统筹已从旧文件机械拆出这些函数，行为没改。不要再编辑 `runtime_ops.go/views.go/internal.go/entities.go`，它们交 W2。需要修改公共 Home DTO 或路由注册时写建议交统筹。

## 必须通过

1. 关闭 `TestCoordinatorR3HomeRequestQueuesTask`：网页管理员 POST Home 在事务内真正 INSERT 队列，Home 与 task 对上；同请求/相同待办返回原 task，失败重试不制造两套身份或让旧 task 覆盖新 Home。
2. 关闭 `TestCoordinatorR3IncompleteStorageProofDenied`：不再接受“status=READY + 正容量 + 任意 enforcement”。完整 task/owner/namespace/attempt/lease_id/worker_id 及全部 Ready 证据按 schema 必填；只有受支持的硬配额、导出验证、Bound、非 root UID/GID/project 与批准容量均匹配才 Ready。检查当前 Home.provision_task_id；同 status 但卷/身份不同也必须冲突。
3. claim 校验 worker_id；只发 NamespaceReady 任务；发 username、唯一 lease_id、递增 attempt 与 lease 时限。report 禁止 attempt=0/缺字段绕过，拒绝旧任务、旧租约、过期租约与冲突终态；相同已确认结果的回报重试幂等。持久化规范化回执用于对比，不能只比 status。
4. Python Runner 同步新字段，保留幂等注册表、outbox、权限和代理策略。处理成功但 HTTP 回执丢失、执行跨 lease 时限的情况，不能反复分配或无限重发无法接受的陈旧任务。
5. **真实完整测试**：用真实 W2 服务/DB + 真实 Runner + 明确 fake Kube/配额，走公开会话→管理员开通→Runtime NamespaceReady→claim→执行→report→公开 GET Home Ready。不能直接 SQL INSERT task、把 READY 改回 PENDING 来冒充此流程；SQL 仅用于断言与受控故障注入。补缺证据、错身份、旧 lease、重复提交、失败重试、空队列与导出未验证拒绝。

R3 集成脚本在合并后的版本上失败，因为它没有正确回报 NamespaceReady，W2 新 claim 正确地不发任务。统筹已将脚本改为仅创建/删除自己生成的随机数据库，补 CSRF 启动配置；请修测试流程，不放宽 NamespaceReady 规则，也不要恢复 DROP 任意环境变量指定库。

开发工具 Go、PostgreSQL、Python 均已在普通用户目录。不能因涉及后台 Go 就把任务退回 W2；可以只先交队列+回执的独立提交，供统筹合成。保留现网、旧 Home/卷/身份与 Scratch 禁用；不运行 root、集群写或现网迁移。报告附 commit、完整真实往返证据及未执行项。

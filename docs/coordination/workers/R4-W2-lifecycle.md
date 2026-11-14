# W2：只修权限与资源账本证据链

从 `/home/jay1an/coder/development` 的 `coordination-round4-v1` 建独立 `worker/w2-round4`，保留原成果，不拆代理。R3 官方 Cookie、未知绑定/超额拒绝、绑定重试与合法 CPU 路径已通过统筹复验，不重做它们。

先读 `AGENTS.md`、`docs/reports/COORDINATOR-R3.md`、`contracts/R4-EVIDENCE.md`、`contracts/runtime-evidence.v1.1.schema.json`、`scripts/review/README.md` 与 root 约定。

范围：Lab Policy 中除 W1 新独占存储文件之外的策略/账本/观察/绑定/HTTP、helper、部署清单、内部契约与新测试；报告 `W2-R4.md`。存储队列/claim/report 已交 W1，不再改那些文件。迁移用 **0005_runtime_evidence.sql**，不改旧已执行迁移。公开冻结 schema 由统筹维护。

## 用现有失败探针驱动修复

- `ForeignObservationCannotCommit`：当前任何带 workspace_id 的 running 记录都能把最新预留兑现，owner/Namespace/build/UID 不核验，Commit 错误还被忽略。按新 schema 对齐指定绑定/实例、校验时序与观察完整性；错误不能仍报告 accepted。
- `UnknownStateDoesNotExpire`：未收到观察时 600 秒仍自动退账。只有权威失败/不存在证据才释放；网络/控制器不工作时保持保守占用并报告异常。不要用不新鲜的 pending 行永久挡住清扫。
- `CurrentApprovedGPUStillAllowedAfterCommit`：一次 Grant 使用在 commit 后成为 EXHAUSTED，decide 就把同一已授权实例拒绝。区分申请次数与当前实例资格，按绑定 reservation 的 Grant 检查；不同实例/新 build 仍按使用次数和时效检查，不重新开放额度。
- `PendingStopReleasesReservation`：Pending→停止→missing 的 RESERVED 无法释放，历史 pending 行又阻止过期。覆盖未 Running 就停止、失败、重启和新旧 build 的完整账本变化。
- `WrongObjectCannotReleaseCurrentInstance`：旧 UID missing 会退掉另一个仍运行 UID 的占用。released 必须校验 schema 的指定 reservation/build/revision/UID/scan，不能找 latest live；相同已释放实例重试确认成功，旧实例不能释放新实例。

## W3 需要的 producer

1. admit、binding 与账本保持原子/可恢复；不同 build 不能在旧对象还存在时提前退还容量。同 build 幂等但不得把已经 EXPIRED/RELEASED 的意图重放成可用许可。
2. helper 从真实官方 API 核实后提供 R4-EVIDENCE 规定的字符串输出（含 namespace/home/UID/GID/build/reservation/revision），未知身份拒绝。不要让 Terraform 变量携带 token。统筹已修复 contains 第二参误传 list、删除未用敏感变量；你不必重复修该点。
3. desired-state 的 Home identity/工作区版本、有效 Grant 预算与 revision 真实可用；Scratch 与系统 ephemeral requests 分开，多工作区并发也有足够系统开销。参数化候选 Coder Namespace/SA/Service/port，停止硬编码旧 lab-coder-pilot。
4. 部署中内部服务现在仍绑 127.0.0.1、没有可达 Service/端口和正确 NetPol，其他 Pod 无法调用。输出角色隔离且能互通的候选清单；公共网关只通公共监听，内部绝不公开。Secret 只有占位符，不写真实 token。
5. Cookie 写操作严格要求已配置的 Origin 与 CSRF，缺失 Origin/未配置不静默交给网关。Header-only CLI 仍可验证。`stop_running=true` 目前只记审计没有真实动作，首期应在任何修改前明确拒绝不支持的请求，不能返回“已停止”。

先交 helper/字段与证据校验的可集成提交，让 W3 开始正向流程；随后补全部并发、重启、到期/撤销与乱序回报测试。不得只跑 unknown workspace 的拒绝链路。真实 coderd 的用户态隔离实验不需要 root，应尽可能做；不能把所有认证/模板验证留给集群。

现网迁移、root、Kubernetes 写继续禁止。交 commit、`docs/reports/W2-R4.md`、精确接口版本、正向与拒绝证据、未执行项；存储相关依赖写明等 W1 修订后的同一集成 ref。

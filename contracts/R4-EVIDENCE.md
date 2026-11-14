# 第四轮补充：可信证据、队列与文件归属

公开 Portal API v1.1 不变。本文件补足 FREEZE 中已经要求、R3 仍未实现的绑定和租约字段，不新建服务或换架构。机器可读目标是 `runtime-evidence.v1.1.schema.json` 和 `storage-wire.v1.1.schema.json`；W1/W2/W3 在同一开发标签上按此修订，不再使用各自旧样例猜字段。目标仍不等于部署验收通过。

统筹 R4 合成后的首期约束：不同 build/规格变更先停止并确认释放，旧实例还存活时返回 previous_instance_still_live；不提供无中断在线换规格。并发兑现/释放按同一 subject/reservation 串行，旧 Pod missing 不能释放仍有活跃替换 Pod 的实例。本机证据见 COORDINATOR-R4，现场仍未通过。

## 计算对象与额度

1. `workspaces/admit` 从官方 Coder 核实身份、build 和参数，原子或可恢复地保存 reservation 与 binding，返回字符串安全的 helper 结果。除已有 `allow/reservation_id/spec_revision`，helper 还返回 `build_id/namespace/home_claim/home_volume/uid/gid`；身份来自可信 Home 注册结果。未知身份拒绝，不能猜成 10000。
2. 主模板所有受管计算对象先依赖 gate，Pod 受保护标签增加 `lab.example/build-id`、`lab.example/reservation-id`、`lab.example/spec-revision`，连同已有 owner/workspace/managed-by 校验。Secret 只由 provisioner 环境读取，不作为 Terraform 变量、query 或输出。合成 import/preview 与真实 build 必须明确区分；真实 build 不能靠空 login_type 跳过权限。
3. W3 的准入请求 subject 也携带 `build_id/reservation_id/spec_revision`；W2 对上现存绑定和有效账本。每个对象重复检查同一已授权实例，不重新消耗 Grant 次数。额度中标准/高性能 GPU 分别核算，不因 total 相同而换池。
4. Observation 使用 schema 的完整身份，成功 LIST 每轮产生唯一 `scan_id`；`missing` 保留之前对象的 name/uid，只在 `list_complete=true` 时回报。LIST 失败只表示未知。W2 先验证 owner/Namespace/build/reservation/revision 和观察时序，再改变账本；忽略或拒绝旧 build/UID 和乱序数据，不能吞掉兑现错误后仍返回 accepted。
5. ReleasedRequest 明确指向一个 reservation/build/revision/UID 与对应 scan。服务端锁定指定 reservation，不用“latest live”代替；存在别的当前对象时不能因旧 Pod missing 退账。同一个已完成释放重试仍可确认成功；W3 只有收到该指定实例确认后才清除持久状态。未确认或 released=false 保留证据并重试。
6. Pending、Running、Terminating、控制器重启、先停后起与更新分别有流程证明。Pending 停止也要能释放 RESERVED；真实 Running 不因超时清扫退账。没有权威证据时保守占用并报告异常，不能“没收到观察 = 没有对象”。新的 build 不提前退掉尚存在的旧实例占用。
7. Grant 的“新申请次数用完”与“当前已获批实例仍有效”分开。当前实例重复准入/额度投影不能只找 `GrantActive`；到期、撤销与新启动的检查仍保留，首期不自动删除既有任务。
8. desired-state 使用真实 Home identity、当前绑定和足以变化的 revision；管理员改额度、Home Ready、Grant 变化不能因 revision 不变而丢失。系统 ephemeral-storage 按允许并发数计入模板每 Pod 的 128Mi requests，独立于 Scratch；Scratch 首期继续禁用。

## 存储队列与回执

- 管理员 POST Home 必须在同一事务登记 Home 状态与真正的 `storage_tasks` 记录；已有 PENDING/LEASED 的相同开通返回原 task，重试不换 task。UI 的 Idempotency-Key 需要可审计的幂等语义。
- claim/report 路径不变。claim 只发 NamespaceReady 的任务，包含 username、批准容量、`attempt/lease_id/worker_id/leased_until`；`lease_id` 每次领取重新生成。report 不接受缺失或为 0 的 attempt 作为兼容路径。
- 服务端校验当前 task/owner/Namespace/claim/volume/租约/容量/身份及全部 Ready 证据。失效 lease、被替换 task、错误状态、未知 enforcement 拒绝。Ready 证据不得以“字段没传，所以没失败”处理。
- Terminal 回报比对持久化的完整规范化结果；完全相同的重复允许，status 相同而身份/卷/容量不同仍冲突。旧 task 不能覆盖 Home 当前 provision_task_id。既有 Home 的 UID/GID/project/volume 不重新分配给别人。
- 无法验证的 LEGACY 导出不是新 Home Ready 证据。迁移旧卷单独审阅；不删除原卷、注册表与数据。

## 本轮明确文件归属

为减少 W2 负担，统筹已做**不改行为的文件拆分**：

| Owner | 文件/职责 |
| --- | --- |
| W1 | `services/lab-policy/internal/store/storage_tasks.go`、`internal/model/storage_tasks.go`、`internal/httpapi/storage.go`，加原存储执行器与测试 |
| W2 | 其余策略/账本/绑定/观察/释放、官方 Coder/helper、部署参数与运行证据契约 |
| W3 | Runtime/controller/admission、主工作区模板、运行清单和跨服务创建/停止流程 |
| W4 | 独立 Portal 页面、适配器、真实公开 API 测试与 UI 文案 |

W1 新迁移用 `0004_storage_tasks.sql`，W2 用 `0005_runtime_evidence.sql`，不要修改已执行的旧迁移。W1 不再改 `views.go/runtime_ops.go/internal.go/entities.go`；需要公共类型由统筹或负责方协调。W3 消费 helper 输出，helper 实现由 W2 修改。

W1、W2 的存储和生命周期测试可各自独立开发；W3 的最终允许/停止流程必须用两方修订后的**同一集成提交**，不在旧 baseline 上重复验证失败路径后宣称闭环。root、集群写与现网变更继续待用户和统筹联合验收。

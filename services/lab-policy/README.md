# Lab Policy

Policy 负责回答三个问题。当前是谁，这个账号可以申请什么，哪些额度现在仍被占用。业务状态持久化在 PostgreSQL，实际创建和停止工作负载由 Coder 与 [Runtime](../lab-runtime/README.md) 负责。

## 从入口跟一次请求

1. [主程序](cmd/lab-policy/)组装依赖。[路由](internal/httpapi/serve.go)分开对用户和对平台组件的接口。用户请求通过[身份校验](internal/auth/)关联不可变的 Coder 用户 UUID。用户改名时不能重建资源归属。管理员权限由平台登记决定。
2. [API 处理](internal/httpapi/api.go)结合[严格输入解析](internal/httpapi/readers.go)处理请求。[公开视图](internal/httpapi/publicview.go)只返回调用方需要的字段。不要把内部存储记录、鉴权头或上游错误全文返回前端。
3. [规则计算](internal/engine/)和[事务存储](internal/store/)共同决定是否接受请求。修改额度要连同并发、重复请求、申请取消以及审计一起验证。
4. Runtime 通过[内部接口](internal/httpapi/internal.go)取期望状态并回报实际结果。平台保留额度直到有足够证据表明工作负载已退出。门户上的请求成功与 Kubernetes 已完成操作是两个时间点。

## 同一工作区为什么不会重复占卡

[启动接口](internal/httpapi/workspace_admission.go)先向 Coder 核对当前账号、工作区、启动编号和模板参数，再进入[一次数据库事务](internal/store/workspace_admission.go)。外部请求不占着数据库锁。

1. [预留额度](internal/store/admission.go)先锁定账号。同一次启动重试会重新核实账号和个人盘可用性。新启动按最新额度和[显卡库存](internal/store/gpu_inventory.go)分配。
2. 选择个人镜像时，在同一事务中重新确认归属和可用性。[工作区登记](internal/store/workspace_registration.go)首次写入时保存硬件配置，重试从同一条记录返回，不重新分配显卡。
3. 额度、库存、绑定和相应审计记录一起提交。数据库返回错误时禁止在请求层另外退还额度，同一启动可能已被另一条请求成功处理。后续启停由[运行证据](internal/store/evidence.go)确认。
4. 调整这条路径应同时运行[并发登记](internal/store/binding_replay_test.go)与[写入失败和重试](internal/store/workspace_admission_test.go)测试。只预留、不登记的中间状态只能通过测试辅助函数构造。
5. 已启动的工作区需核对实例编号和完整清单，同名旧实例的停机消息不能替换新实例。主动停机和后台回收共用一个条件，锁定账号后再次确认。同一笔额度只归还一次。未创建实例另查[空清单](internal/store/never_created.go)和 Coder 状态。用[回收并发测试](internal/store/evidence_release_test.go)复核重试、锁等待和审计失败回滚。

## 常改路径

| 问题 | 入口和状态变化 |
| --- | --- |
| 重复提交或账号操作等待 | [回放记录](internal/store/idempotency.go) · [请求锁](internal/store/idempotency_lock.go) · [单连接与取消测试](internal/store/idempotency_lock_test.go) |
| 自定义资源模板 | [版本与事务](internal/store/resource_templates.go) → [建号首次登录](internal/store/enrollment.go) 或 [已有账号差异套用](internal/store/template_assignment.go) |
| GPU 模拟记账 | [采集](internal/store/credit_capture.go) → [区间和费率](internal/credits/simulation.go) → [月度汇总](internal/store/credit_month.go) · [结束核对](internal/httpapi/credit_history.go) · [权限与计量边界](../../docs/design/GPU-CREDITS.md) |
| 管理员 GPU 用量 | [全员月报](internal/store/credit_overview.go) · [当前占用与排队](internal/store/gpu_live.go) · [设备匹配和过期检查](internal/httpapi/gpu_live.go) · [接口测试](internal/httpapi/gpu_overview_test.go) |
| GPU 历史趋势 | [采集来源](internal/httpapi/gpu_capture.go) → [计算与分配](internal/gpuhistory/sampling.go) → [连续区间](internal/gpuhistory/continuity.go) → [小时汇总](internal/store/gpu_history_write.go) · [日历](internal/gpuhistory/period.go) · [趋势查询](internal/store/gpu_history_read.go) · [个人占卡](internal/store/gpu_history_user.go) · [数据库测试](internal/store/gpu_history_test.go) |
| 账号列表与配额调整 | [整页查询](internal/store/subject_list.go) · [列表与详情共用字段](internal/store/account_read.go) · [分页开销测试](internal/httpapi/admin_roster_test.go) · [修改和审计](internal/store/subject_update.go) · [授权列表](internal/store/grant_list.go) · [审计索引](internal/store/audit_list.go) |
| 账号姓名与身份 | [名册版本](migrations/0043_member_names.sql) · [更新和重试](internal/httpapi/member_name.go) · [目录回读](internal/members/display_name.go) · [持久化](internal/store/member_name.go) |
| 学生权限、导师与毕业 | [管理和内部接口](internal/httpapi/student_services.go) · [开通与调整](internal/store/student_services.go) · [回执和停用](internal/store/student_jobs.go) · [保留原盘](internal/store/student_exchange.go) · [迁移](migrations/0039_student_services.sql) |
| 管理员建号、重置密码 | [登记](internal/httpapi/members.go) · [重置](internal/httpapi/member_password.go) → [统一登录服务](internal/members/) · [首次关联](internal/store/registration_link.go) |
| 个人盘手动备份 | [提交](internal/store/home_backup.go) → [按到期次序领取](internal/store/home_backup_claim.go) → [回执](internal/store/home_backup_report.go) · [并发和重放测试](internal/store/home_backup_queue_test.go) |
| 新生首次开通 | [HTTP](internal/httpapi/enrollment.go) → [资格、档位和事务](internal/store/enrollment.go) → [存储任务](internal/store/storage_tasks.go) → [个人盘初始化](internal/store/home_init.go) |
| 模板卡数和平台不一致 | [交互式模板](internal/model/workspace_templates.json) · [参数核对](internal/workspacecatalog/parameters.go) · [硬件和资源池](internal/httpapi/workspace_hardware.go) |
| 个人镜像中途断开 | [分片与完成](internal/httpapi/personal_upload.go) · [分片记录](internal/artifact/receipt.go) · [存储服务](../../deploy/workspace-images/personal-ingest/service.py) |
| 目录缺环境或版本错误 | [数据库读取](internal/store/environment_catalog.go) · [固定目录映射](internal/httpapi/workspace_catalog_file.go) · [个人镜像入口](internal/httpapi/workspace_personal.go) |
| 用户不能启动某个环境 | [工作区镜像](internal/httpapi/workspace_images.go) · [参数](internal/params/spec.go) · [准入](internal/store/admission.go) |
| 工作区列表、版本和临时显卡 | [Coder 本页构建](internal/coderaccess/workspace_list.go) → [归属校验及展示](internal/httpapi/workspace_page.go) → [本页绑定、临时额度](internal/store/workspace_bindings.go) |
| 个人盘用量过期 | [上报与降级](internal/httpapi/disk_usage.go) · [按账号、卷保存最新值](internal/store/home_disk.go) |
| 工作区配置或额度回报异常 | [一致读取账号、授权与用量](internal/store/runtime_snapshot.go) · [账号计算](internal/store/runtime_account.go) · [批量核对版本和回报](internal/store/namespace_status.go) |
| 工作区已经停止，额度还没回来 | [实例记录](internal/store/evidence.go) · [停机确认](internal/store/release_instance.go) · [后台回收](internal/store/expiry.go) · [统一记账](internal/store/reservation.go) · [停止](internal/store/stop.go) |
| 发布期间训练为何仍排队 | [调度检查](internal/store/training_dispatch.go) · [Runtime 切换](../../scripts/operations/r71/dispatch_guard.py) · [提交、暂停、取消与恢复测试](../../scripts/review/local/training.py) |
| 工作区与训练同时申请 | [用途和状态](internal/store/ops.go) · [总量校验](internal/store/gpu_requests.go) · [每种用途一条](migrations/0042_pending_request_use.sql) · [单次训练授权](internal/store/training_authorization.go) |
| 管理员只批准部分卡数 | [审批事务](internal/store/approval.go) · [工作区及历史预算](internal/store/workspace_approval.go) · [训练权限与学生档位回归](internal/store/managed_approval_test.go) |
| 学生档位与网盘权限 | [配置目录](internal/model/student_access.json) · [独立项目挂载](migrations/0041_project_views.sql) · [账号后台](../../scripts/operations/r79/README.md) |
| GPU 任务选卡与记录 | [硬件契约](../../contracts/training-hardware.md) · [训练配置](internal/model/training_hardware.go) · [节点匹配](internal/store/training_nodes.go) · [计算额外卡数](internal/store/extra_cards.go) |
| 撤销时任务状态发生变化 | [授予和撤销](internal/store/ops.go)与分派共用成员行锁。中止独立训练须在同一事务核对任务编号，普通撤销不能授权停训。[并发验证](internal/store/grant_revoke_test.go) |
| GPU 任务还在排队或未释放 | [请求](internal/httpapi/training.go) → [训练计划](internal/store/training.go) → [调度、复核和回报](internal/store/training_dispatch.go) |
| 个人盘开通、扩容或实验盘重开 | [卷归属和历史回执](internal/store/volume_binding.go) · [个人盘确认](internal/store/home_ready.go) · [实验盘恢复](internal/store/student_exchange.go) · [同一账号的两块盘与并发测试](internal/store/home_volume_test.go) |
| 工作区停机后查看磁盘 | [已有挂载采样](../../scripts/operations/r75/mounted.py)与[读取用量](internal/httpapi/mounted_disk.go)使用同一份卷绑定标识。先确认本人当前的开通记录，再读取对应样本。样本不授予访问权限 |
| 项目与只读数据分盘 | [创建时检查来源](internal/store/training.go) · [调度和运行时复核授权](internal/store/training_dispatch.go) · [单文件与公共库协议](../../contracts/portal-training.v1.openapi.yaml) |
| 从网盘选项目、收回实验盘权限 | [存储可见性](internal/httpapi/storage_access.go) · [交换盘](internal/store/exchange.go) · [训练目录绑定](internal/store/training_exchange.go) |
| 读取 Coder 数据和连接入口 | [Coder 客户端](internal/coder/) · [工作区读取](internal/coderaccess/) · [资源服务](internal/resources/) |

## 修改前先确定边界

- [建号记录](migrations/0038_member_registration.sql)只保存关联和状态。含密码的请求使用单独入口，保留管理员、来源和 CSRF 校验，禁止将请求体或其摘要写入通用幂等表或审计。启用后重复建号不能改密码。路由和部署见[账号管理](../../scripts/operations/r77/README.md)。
- 开通只适用于符合条件的未配置账号。相同请求重放不能多领额度、分配第二个 UID 或再建一个盘。已配置的用户走现有管理功能。开通与授予 GPU、交换盘或论文导师是不同操作。
- 独立训练从提交到调度需要再次核对当前可用权限。指定交换盘时绑定本次选中的盘，撤权后排队中的任务不能转到别的盘上执行。
- 交互式 GPU 和任务共用额度。不能根据 GPU 利用率推断卡已空闲，不能根据某次上游调用超时释放已经登记的资源。
- 变更持久化结构在 [migrations](migrations/) 追加迁移，通过[迁移加载器](internal/store/migrations.go)执行。已生效的迁移保留。当前训练、实验盘与入门开通分别见 [0034](migrations/0034_training_jobs.sql)、[0035](migrations/0035_training_exchange.sql)、[0036](migrations/0036_student_enrollment.sql)。
- 对外协议见[契约](../../contracts/)。新增扩展要同步[门户](../../web/lab-portal/README.md)和真实消费者的兼容测试。旧版 schema 只覆盖它规定的那部分接口。

## 个人盘迁移工具

[命令行入口](cmd/lab-policy-home-migrate/)仅供受控的一次性迁移使用。日常开通或扩容请用[门户](../../docs/operations/RUNBOOK.md#开通个人工作区)。排查问题先看[存储归属巡检](../../docs/operations/RUNBOOK.md#账号与磁盘归属异常)。历史 R34 目录中的二进制不包含后续的回退保护。

在本目录用当前源码构建工具，帮助命令在本地运行，无需数据库。

```bash
mkdir -p ../../target/tools
go build -mod=readonly -trimpath -o ../../target/tools/lab-policy-home-migrate ./cmd/lab-policy-home-migrate
../../target/tools/lab-policy-home-migrate --help
```

- 在已有受控连接的环境中，`plan --owner UUID` 和 `status --owner UUID` 使用 PostgreSQL 只读默认事务。替换为实际 Coder UUID。输出含成员标识，勿粘贴到公开报告。
- `begin`、`switch`、`abort` 要求平台管理员身份，连接现有数据库。只有该工具的 `migrate` 会准备表结构。服务启动时使用的 [store.Open](internal/store/store.go) 仍负责服务自身的版本迁移。
- 开始前核对旧盘已登记身份、原容量和工作区及训练活动。切换后，只有原开通任务尚未确认且绑定没有改变时，才可能取消。已确认或已扩容的盘无法用旧迁移记录退回。相关测试使用[隔离数据库](cmd/lab-policy-home-migrate/arguments_test.go)。

## 本地验证

在仓库根目录执行，Go 版本以 [go.mod](go.mod) 为准。

```bash
python3 -IBu scripts/review/check.py --only policy student --race
python3 -IBu scripts/review/check.py --only http portal --browser
```

同一账号操作和重复提交在独立会话中串行执行。每个服务进程在业务连接池外按需使用至多 4 个数据库连接，空闲约一分钟后回收。锁跨越身份系统调用，事务只覆盖本地写入。取消等待不会把未确认解锁的会话放回连接池。

[测试个人盘](internal/testdb/home.go)只为已有账号提供初始容量与身份。生产开通必须通过存储任务和回执，不用测试方法写状态。

第一条用临时 PostgreSQL 执行数据库测试，还会跑[新生开通和两次工作区启停](../../scripts/review/r71/student_home.py)的跨组件验证。第二条验证公开响应、客户端和页面。详见[本地验证](../../scripts/review/README.md)。`cmd/` 还有离线管理工具和部署辅助程序，请在理解作用范围后使用。

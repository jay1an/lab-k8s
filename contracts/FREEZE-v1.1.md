# 统筹冻结：v1.1 接线与网页接口

此文件与 `portal-public.v1.1.openapi.yaml` 是本轮唯一开发约定，优先于 R1、各 worker 自己的草案和旧 HMAC 实现。代码缺陷清单在 `docs/reports/COORDINATOR-R2.md`。冻结的是接口目标，现有代码仍需修订并验证。

R3 复验后的当前补充为 `R4-EVIDENCE.md`、`runtime-evidence.v1.1.schema.json` 和 `storage-wire.v1.1.schema.json`，明确本文件原已要求的实例/租约 fencing 字段与文件归属。公开 Portal v1.1 保持不变；新派工以 ROUND4 为准，实际验收见 COORDINATOR-R3。

## 公共网页接口

- 独立 Lab API 公共监听，经同源网关提供 `/api/v2/lab/platform`；网页挂 `/lab/`，Coder 原生页面和连接保持官方实现。
- 网页只消费 `portal-public.v1.1.openapi.yaml`，不再直接生成旧 `lab-platform*.yaml` 的客户端。18 个子路径、32 个可达 schema；不包含内部服务端点。
- 正式 Cookie 名：`coder_session_token`。服务端用官方 Coder `/api/v2/users/me` 核验；CLI 的显式 `Coder-Session-Token` header 仍可使用。有 Cookie/header 冲突时拒绝，不能混用他人身份。
- `GET /me` 返回 `csrf_token`，它是 Lab 专用、与已验证会话绑定的 CSRF 值，不能是 Coder session 本身。网页 Cookie 认证的 POST/PATCH/DELETE 必须带 `X-Lab-CSRF`，后端同时验证配置的同源 Origin；跨域/缺 token 拒绝。Header-only CLI 可用单独的明确校验路径。
- `/me`、Home、Grant、Request、Pool 等返回公开 DTO，与 schema 一致；数据库平铺结构可内部保留，不能直接充当公开视图。未知量返回合法 null/缺省，不伪装成 0。
- Platform Admin 从 Lab 权限记录获得，advanced 永不隐含管理员。公共接口不能转发/签名任何内部调用。
- `portal-public/v1.1/examples/` 是固定的合成界面样例，不能用作运行数据或在 API 失败后静默回退。后台能力未完成时网页显示不可用。

## 内部服务接口

使用独立内部监听与按角色分离的 Bearer 凭据。停止使用 HMAC、旧 bridge 前缀、`snapshot` 和旧 `bindings` 读接口。传输需在受控网络并验证 TLS/CA；本机隔离测试可以 loopback HTTP。

| 调用方 | 路径 | 行为 |
| --- | --- | --- |
| runtime | GET `/internal/v1/runtime/desired-state` | 批量可信期望状态，不使用人工 user-file 代替 |
| runtime | POST `/internal/v1/runtime/namespaces` | 幂等回报 NamespaceReady，接受新用户无 Home 的安全引导 |
| runtime | POST `/internal/v1/admission/decide` | 无副作用，只验证现存可信绑定/有效预留/资格/规格/时效 |
| runtime | POST `/internal/v1/runtime/observations` | 完整、可恢复的实际对象证据，用于兑现/对账，不能只写日志 |
| runtime | POST `/internal/v1/workspaces/{id}/released` | 只有真实释放证据充分才退占用；超时或 LIST 错误不是“已消失” |
| provisioner | POST `/internal/v1/workspaces/admit` | 官方 Coder 核实 owner/build/spec 后，先持久化预留与可信绑定再允许创建 |
| provisioner | POST `/internal/v1/workspaces/{id}/binding` | 保留为幂等确认接口；不能成为创建后才建立权限的唯一机会 |
| storage | POST `/internal/v1/storage/tasks/claim` | 请求 `{worker_id,wait_seconds}`；返回 `{api_version,kind,task:null 或单个任务}` |
| storage | POST `/internal/v1/storage/tasks/{id}/report` | 平铺 `status/claim/volume/uid/gid/project_id/hard_limit_bytes/enforce/...`，W1 规范化结果后提交 |

### 存储任务

任务至少有 `task_id`、`coder_user_id`、`username`（仅显示）、`namespace`、`quota_bytes`、`attempt`、`leased_until`。Namespace 与 claim 按完整 UUID 派生，用户不能指定路径/UID/命令。只有 NamespaceReady 后才能领取可执行任务。

回报 Ready 要求：任务 owner 与当前任务一致、没有过期/被替代的尝试；Namespace、claim、volume、UID/GID/project 与容量经过校验；容量等于批准额度、服务端强制机制明确。平铺回报携带 `namespace_ready`、`home_ready` 和 NFS 导出验证状态，只有全部满足才能置 Ready。重试使用原 task ID；相同结果幂等，冲突或陈旧结果拒绝。具体租约 fencing 字段由 W2 写入机器可读内部 schema，并保持本文件的状态语义。

### 期望状态与计算生命周期

- Namespace `coder-u-<完整 UUID>`，owner 标签 `lab.example/owner-id`，Home claim `home-<uuid32>`。
- 统一使用 W2 v1.1 完整样例的结构。Home 至少提供 `claim/volume/ready/namespace` 和已核实身份；Workspace 提供可核验的 build/reservation/spec_revision。不能一份样例写 `home.ready` 而实现只回 `home.status`。
- NamespaceReady、HomeReady、WorkspaceReady 独立。未开通 Home 时先创建 Namespace 和明确零计算额度；Home Ready 后才允许工作区。
- 0 明确表示零；未配置不可变成不限额。有效预算纳入当前 Grant，不能只投影基础层级。基础临时存储开销与 Scratch 分开，Scratch=0 不得使合法 CPU 工作区的 128Mi 必需请求无法调度。
- 同一 build 重试幂等，不同 build 有新授权版本；绑定建立早于资源创建，owner 不可变、合法规格可版本化。没有绑定必须拒绝，不能靠 namespace 总额度放行。
- Admission 重复检查不扣额度。运行/等待调度对象根据同一个有效预留确认占用，停止请求提交不代表资源已释放。
- 运行中的工作区不能因 600 秒预留清扫而退账。超时只在确认构建失败且不存在相关对象时释放；状态未知时保持保守占用并告警。
- 释放不能只依靠进程内 seen 集合；需从持久绑定/账本恢复，并使用成功的权威观察和 build/对象 UID 防止旧报告释放新实例。
- 候选 Coder Namespace/Service/port/Provisioner SA 由统一配置传入，不能混用旧 `lab-coder-pilot` 与新 `lab-coder-official`。首期不给 T4 新增阻断 CPU-only 的 GPU NoSchedule taint。

## 并行安排

W1/W2/W3 只做针对性修订。W4 可依据已冻结的公开 DTO 与 fixture 开发独立网页；真实联调等后端契约测试、权限回归和跨服务流程通过。root 与集群写仍留给用户和统筹联合验收。

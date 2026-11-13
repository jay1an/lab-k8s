# Lab Platform 契约语义 v1.1（W2 第二轮候选，待统筹冻结）

配套 `lab-platform.v1.1.openapi.yaml`。本文只写 schema 表达不了的约束，并逐条回应统筹问题单
B01/B02/B03/B05。v1.1 与 v1.0 的公共业务接口保持兼容；内部接口与命名不兼容旧版，属有意变更。

---

## 1. 命名（回应 B01）

| 对象 | 规则 | 例子 |
| --- | --- | --- |
| 用户 Namespace | `coder-u-<完整规范 UUID>`，小写，不截短 | `coder-u-11111111-1111-4111-8111-111111111111` |
| Namespace 归属标签 | `lab.example/owner-id=<完整规范 UUID>` | 与上一行同值 |
| 管理标签 | `lab.example/managed-by=lab-runtime` | W3 投影 |
| 个人 PVC | `home-<uuid32>`（UUID 去连字符） | `home-11111111111141118111111111111111` |
| 公共卷 | `datasets`、`models` | 只读 |
| 公共路由 | `/api/v2/lab/platform` | 独立网关 → Lab API |
| 内部路由 | `/internal/v1` | 独立监听，绝不经过公共网关 |

**取消**：8 位十六进制 Namespace 派生、`workspace_bindings(namespace)` 唯一索引、
`lab-ws-` 前缀。同一用户可以拥有多个 Workspace，namespace 不再唯一；唯一性改由
`workspace_id` 主键保证。

旧系统标签（如 `resources.lab.internal/user-id`）只作显式兼容读取，不参与新归属判定。

---

## 2. 鉴权与监听（回应 B02）

### 2.1 两条独立的监听

| 监听 | 地址 | 路由 | 允许的凭据 |
| --- | --- | --- | --- |
| public | `0.0.0.0:8099`（网关可达） | `/api/v2/lab/platform/**` | Coder 会话（cookie `CoderSessionToken` 或头 `Coder-Session-Token`） |
| internal | `127.0.0.1:8100` 或集群内 Service（网关**不可达**） | `/internal/v1/**` | `Authorization: Bearer <service token>` |

- 内部监听不注册任何公共路由；公共监听不注册任何 `/internal` 路由，且对 `/internal/*` 一律返回 `404`，
  避免泄露存在性。
- 不存在“代理 + 共享签名”的中间层。旧 `policy-bridge` 已停用，不得部署。
- 服务 token 是随机的 32+ 字节，按角色签发；服务端只保存哈希。角色绑定在服务端配置，不由请求声明。

### 2.2 角色矩阵

| 角色 | 允许的端点 |
| --- | --- |
| `runtime`（W3） | `admission/decide`、`runtime/desired-state`、`runtime/namespaces`、`runtime/observations`、`workspaces/{id}/released` |
| `storage`（W1） | `storage/tasks/claim`、`storage/tasks/{id}/report`、`runtime/observations`（仅 storage 来源） |
| `provisioner`（受控模板 helper） | `workspaces/admit`、`workspaces/{id}/binding` |

跨角色调用返回 `403 ACCESS_DENIED` 并记审计。公共会话调用任何内部端点返回 `401 UNAUTHENTICATED`。
同一主机/集群身份不放宽角色；不提供“管理员万能 token”。

### 2.3 公共身份

Lab API 直接验证 Coder 会话：把用户提供的会话凭据原样转发到 `GET /api/v2/users/me`，
**只接受 200 响应**并取 `id` 作为 `coder_user_id`。用户名、邮箱、角色、Namespace、workspace、
tier 一律不从请求体或普通头读取。

- 管理员资格来自 Lab 自己的 `platform_admins` 表，**不**把 Coder owner 自动视为管理员。
- 首个管理员只能由受保护配置引导：启动时读取 `LAB_POLICY_BOOTSTRAP_ADMIN`（单个 UUID）或
  从只读文件 `bootstrap-admin`；不存在“第一个请求者成为管理员”。
- 普通网页拿不到任何服务 token；token 只在服务端进程环境或 `0600` 文件中。

---

## 3. 可信工作区绑定（回应 B01/B05）

### 3.1 不修改 Coder 源码

Link 由**受控模板 helper** 在每次 Terraform apply 时建立，不依赖 `wsbuilder` hook，也不信任
用户 Label。helper 的凭据是 provisioner 角色的服务 token，随模板注入，**不进入用户参数、
日志、工作区或 Terraform state**。

### 3.2 链路

```
Coder 会话 ──GET /api/v2/users/me──▶ coder_user_id (UUID)
                                          │
每次 build（create/start/update/restart）
  provisioner 注入 CODER_WORKSPACE_ID / CODER_WORKSPACE_BUILD_ID
  （provisioner/terraform/provision.go:373,379）
                                          │
  helper: POST /internal/v1/workspaces/admit
     { coder_user_id, workspace_id, build_id, template_id, template_version_id, build_intent }
                                          │
  Lab API 用自身服务账号交叉核对（官方公开 API）：
     GET /api/v2/workspacebuilds/{build_id}     → workspace_id, template_version_id, transition
     GET /api/v2/workspaces/{workspace_id}      → owner_id, template_id
     GET /api/v2/workspacebuilds/{build_id}/parameters → cpu/memory/gpu_count/scratch_gib
                                          │
  规格由 Lab API 从参数重算，不采用 helper 自报的 spec
                                          │
  资格 + 额度 + Home Ready → Reservation（幂等键 = hash(build_id)）
                                          │
  helper 继续 apply；失败则 apply 失败 → 构建失败（fail closed）
                                          │
  apply 成功后 helper: POST /internal/v1/workspaces/{id}/binding
                                          │
  W3 admission 读 binding + 只读 decide，校验 Namespace/owner/spec
```

### 3.3 覆盖范围

| 路径 | 是否经过 helper |
| --- | --- |
| 原生网页 Create / Start / Restart / Update | 是（每次 build 都执行 Terraform） |
| `coder create/start/restart/update` | 是（同一 build 流程） |
| 直接 `POST /api/v2/users/{user}/workspaces` | 是（触发 build） |
| autostart / autostop | 是（触发 build；stop 不产生资源，helper 只做只读检查） |
| 直接 `kubectl apply` Pod | 不经过 helper；由 W3 admission 用 binding 拒绝 |

**stop / delete** 不经过 `workspaces/admit`（释放容量不应被额度阻止）。占用释放由 W3 在观测到
Pod 消失后调用 `workspaces/{id}/released`。

### 3.4 竞态与失败

| 情况 | 行为 |
| --- | --- |
| helper 先成功、apply 随后失败 | 预留保留到超时（默认 600s）后清扫；不占用用户额度 |
| apply 成功、binding 未登记 | 工作区可运行；W3 admission 找不到 binding 时拒绝新 Pod（失败关闭），并产生 `build_without_pod` 对账项 |
| 同一 build 重试 | `build_intent` 由 build_id 派生，返回同一预留，不重复扣额度 |
| 不同次 build | build_id 不同 → intent 不同，各自独立预留；不会永久复用“workspace+transition” |
| Coder API 不可达 | helper 收到 5xx，apply 失败；不放行 |
| 规格被 helper 篡改 | 无效：Lab API 以官方参数接口重算为准 |

### 3.5 已知残余风险

模板可被 `Template Admin` 修改。若模板移除 helper，构建将不再预留；此时只剩 W3 admission 依据
binding 拒绝——而新工作区没有 binding，会被拒绝。因此“移除 helper”表现为功能不可用，而不是越权。
Template Admin 本身是受信角色。

---

## 4. 状态机（v1.1 修订）

### 4.1 Workspace 规格版本

同一 `workspace_id` 可以有多个 `spec_revision`。新 build 的合法规格更新**不会**与旧版本冲突：

```
binding(workspace_id, spec_revision) 只追加
当前有效版本 = 最新 build 对应的 spec_revision
旧版本保留为历史；不删除、不覆盖
```

`workspace_bindings(namespace)` 唯一索引取消；`(workspace_id, spec_revision)` 唯一。

### 4.2 Reservation

```
RESERVED ──(Pod 观测为 running)──▶ COMMITTED ──(Pod 观测消失)──▶ RELEASED
    │                                   ▲
    └──(600s 超时/构建失败)──▶ EXPIRED    └──(规格变更)──▶ 旧版本 RELEASED，新版本 RESERVED
```

- `COMMITTED` 只在**观测到工作负载运行**后建立，不在提交 build 记录时建立。
- `RELEASED` 只在观测到 Pod 消失后建立，不在提交 Stop 时建立。
- `RESERVED` 计入预留；`COMMITTED` 计入占用；互斥转移。

### 4.3 对账状态

`runtime/observations` 驱动以下漂移（`Drift.kind`）：

| kind | 含义 | 处理 |
| --- | --- | --- |
| `build_without_pod` | 有 build、长时间无 Pod | 超时后释放预留 |
| `pod_without_build` | 有 Pod、无对应 build | 拒绝并告警（可能是绕过） |
| `ledger_without_object` | 账本有占用、集群无对象 | 标记待回收，人工/自动释放 |
| `object_without_ledger` | 集群有对象、账本无占用 | 拒绝新请求并告警 |
| `spec_mismatch` | 对象规格 > 绑定规格 | 拒绝并告警 |
| `stop_not_completed` | 已提交 stop 但 Pod 仍存在 | 保持占用，不提前释放 |
| `node_unreachable` | 节点失联 | 保留占用并标记 unknown，不当作已释放 |

对账永不自动删除工作区或数据；只调整账本与状态。

### 4.4 Home

```
NOT_CONFIGURED ──管理员配置配额──▶ PROVISIONING ──W1 回报 READY──▶ READY
                                        │
                                        └──FAILED──▶ 可重试
READY ──停用──▶ SUSPENDED
```

- 任务包含 `task_id / coder_user_id / username / namespace / quota_bytes`，**不含路径、命令或 URL**。
- 执行器用 `task_id` 幂等；报价 `lease`（`leased_until`），超时可被重新领取。
- `READY` 必须带 claim/volume/uid/gid/project_id/hard_limit/enforce；只有声明没有强制不得 READY。
- Home 与 Namespace 解耦：用户可先有 Namespace 与零计算额度，再有 Home；不构成循环依赖。

---

## 5. 额度与授权（回应 B05）

- 有效额度 = 基础额度 + 仍有效 Grant 的最大规格（逐维度相加），到期即减少增量；
  **不主动终止**运行中的任务，只影响新建/扩大规格/重启。
- 账本、K8s ResourceQuota、每池判定使用同一口径：`used + reserved ≤ effective_limit`。
- 零额度显式投影为 0；`desired-state` 中任何配额字段缺失即为契约违规。
- Admission `decide` 只读；W3 对 Deployment/ReplicaSet/Pod 的重复检查不会重复扣额度。

---

## 6. 幂等、并发与版本

| 操作 | 幂等键 | 语义 |
| --- | --- | --- |
| `workspaces/admit` | `build_intent = sha256(build_id)` | 同键返回同一 Reservation |
| `workspaces/{id}/binding` | `(workspace_id, spec_revision)` | 同键同内容幂等；不同内容追加新版本 |
| `storage/tasks/{id}/report` | `task_id` + 状态 | 重复回报返回当前 Home |
| `runtime/namespaces` | `revision` | 旧 revision 不覆盖新状态 |
| 公共 `POST` | `Idempotency-Key` | 24 小时回放 |

并发：准入在 `SERIALIZABLE` 事务中先锁用户账本行，再判定与写入；同用户并发创建最多一个成功。

版本：`GET /meta` 返回 `contract_version=1.1.0` 与 `policy_version`。
新增可选字段/枚举值兼容；删除字段或改单位需要新前缀。

---

## 7. 从 v1.0 迁移

| v1.0 | v1.1 |
| --- | --- |
| `/internal/v1/admission/workspace-build` | `/internal/v1/workspaces/admit` |
| `/internal/v1/snapshot/{id}` | `/internal/v1/admission/decide` + `runtime/desired-state` |
| `/internal/v1/namespaces-desired-state/{id}` | `/internal/v1/runtime/desired-state` |
| HMAC `X-Lab-*` | `Authorization: Bearer` + 角色 |
| `lab-ws-<8hex>` | `coder-u-<完整 UUID>` |
| `namespace` 唯一索引 | `(workspace_id, spec_revision)` |

迁移脚本：`services/lab-policy/migrations/0002_round2.sql`，可重复执行，不改写 Coder 表。

---

## 8. 未决项（不阻塞冻结）

1. `constraints` 是否需要覆盖 `priority_class` 与镜像白名单（W3 提）。
2. `runtime/observations` 的批量上限与压缩（当前 2000 条/次）。
3. 节点失联时占用的最长保留时间（当前无限期标记 unknown）。

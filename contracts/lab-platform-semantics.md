# Lab Platform 契约语义 v1.0（W2 提议，待统筹冻结）

本文件补充 `lab-platform.openapi.yaml` 中无法用 schema 表达的行为约束：状态机、账本不变量、幂等边界、
身份链路、模块分工与版本策略。OpenAPI 与本文件共同构成 W2 交付的 v1 契约；统筹冻结后 W3/W4 以此为准。

---

## 1. 身份与可信链路

### 1.1 主体来源

| 入口 | 主体如何取得 | 是否可信 |
| --- | --- | --- |
| 浏览器 / CLI / 原生 Coder UI | Coder 的 `apiKeyMiddleware` 从 `CoderSessionToken` cookie 或 `Coder-Session-Token` 头解析 API key，写入请求上下文 | 是（服务端派生） |
| 平台页面 `/api/v2/lab/platform/**` | 同上，由 Coder 进程内的 bridge 处理，然后注入签名主体信封转发给 lab-policy | 是 |
| lab-policy 内部接口 | `X-Lab-Service-Token` + HMAC 签名；主体必须与签名信封一致 | 是（服务间） |
| 任何客户端自报的 `X-User-Id`、请求体 `subject_id`、`tier`、`is_admin` | 忽略 / 直接拒绝 | 否 |

**规范**：lab-policy 的公网前缀不接受任何“主体”输入。主体只来自 bridge 注入的签名信封。
内部接口的 `subject_id` 仅用于与信封核对，不一致返回 `403 ACCESS_DENIED` 并写 `admission.deny` 审计。

### 1.2 工作区绑定链路

```
Coder 会话 ──(apiKeyMiddleware)──▶ coder_user_id (UUID)
                                      │
                                      ▼
        POST /users/{user}/workspaces 或 POST /workspaces/{ws}/builds
                                      │
                    bridge 读取 request 的 owner/workspace/template/rich parameters
                                      │
                                      ▼
        POST /internal/v1/admission/workspace-build  (subject_id 来自会话)
                                      │
                    lab-policy：资格 + 额度 + 池策略 + Home Ready → 预留
                                      │
                                      ▼
              wsbuilder.Build 创建 workspace_build（事务）
                                      │
                                      ▼
        成功 → commit 预留 + register binding；失败 → release 预留
                                      │
                                      ▼
        binding: workspace_id ↔ coder_user_id ↔ namespace ↔ spec ↔ reservation
                                      │
                                      ▼
        W3 admission webhook 读 binding + snapshot，校验 Pod 的 namespace/owner/spec
```

关键点：

1. **不信任用户 Label**。`lab.example/tier`、`approved=true` 之类标签只用于展示与选择器，不参与授权判定。
2. **不信任公共 Provisioner SA**。Provisioner SA 能写所有用户 Namespace，因此“请求来自该 SA”不能证明
   是哪个学生；必须由 binding 把最终对象关联回 `coder_user_id`。
3. **owner 一致性**。`workspace.OwnerID` 必须等于会话主体；管理员代他人创建需显式 `Platform Admin`
   权限，且审计记录 `actor_id ≠ subject_id`。
4. **spec 由服务端重算**。bridge 从模板版本的 rich parameters 重新解析 `cpu/memory/gpu_count/scratch_gib`，
   不采用前端提交的 spec 字段。模板不在允许列表内 → `ACCESS_DENIED`（fail closed）。

### 1.3 覆盖范围（必须被同一策略约束）

| 路径 | 是否经过策略 |
| --- | --- |
| 原生 Coder 网页创建 / 启动 / 停止 / 重启 / 更新 | 是（同一组 handler） |
| `coder` CLI（`coder create` / `start` / `restart` / `update`） | 是（REST API） |
| 直接调用 `POST /api/v2/users/{user}/workspaces` | 是 |
| 直接调用 `POST /api/v2/workspaces/{ws}/builds` | 是 |
| 自动启停（autostart/autostop lifecycle executor） | 是（同一 gate，见 §6） |
| 运维用 `coder server` 内部任务 / prebuild 认领 | 是（`createWorkspace` 的 build 路径） |
| 直接向 Kubernetes 提交 Pod | 由 W3 的 admission webhook 拦截（本契约提供 binding 与快照） |

---

## 2. 单位与规范化

| 量 | 单位 | 解析规则（bridge 侧） |
| --- | --- | --- |
| CPU | millicores | `"500m"`→500；`"0.75"`→750；`"6"`→6000；超过 3 位小数 → 拒绝 |
| 内存 | bytes | GiB 十进制字符串 × 1073741824，四舍五入到整数 byte |
| Scratch | bytes | `scratch_gib` 整数 × 1073741824 |
| GPU | 整卡 | `gpu_count` 整数；`gpu_model != none` 时按池归类 |

规范化在**服务端**完成，客户端提交的 `cpu_millicores` 只用于显示或对比；不一致时以服务端解析为准，
并在 response 中回显服务端值。

---

## 3. 状态机

### 3.1 Request（申请）

```
                    ┌──────────────┐
     用户提交 ─────▶│   PENDING    │
                    └──────┬───────┘
            管理员批准 ─────┤───── 用户撤回 / 管理员拒绝
                           ▼                     ▼
                    ┌──────────────┐      ┌──────────────┐
                    │  APPROVED    │      │  CANCELLED   │
                    └──────┬───────┘      └──────────────┘
                           │              ┌──────────────┐
       Grant 到期未用 ──────┤              │   REJECTED   │
                           ▼              └──────────────┘
                    ┌──────────────┐
                    │   EXPIRED    │
                    └──────────────┘
```

允许的转移仅此四条：
`PENDING→APPROVED`、`PENDING→REJECTED`、`PENDING→CANCELLED`、`APPROVED→EXPIRED`。
其余转移一律 `409 CONFLICT`。`APPROVED` 是终态之一（不因 Grant 被撤销而回退）。

### 3.2 Grant（授权）

```
SCHEDULED ──(valid_from 到)──▶ ACTIVE ──(valid_until 到)──▶ EXPIRED
                                  │
                                  ├──(管理员撤销)──▶ REVOKED
                                  └──(uses 用尽)──▶ EXHAUSTED
```

`state` 是**派生值**，由 `read(now)` 计算，避免依赖定时任务：

```
if revoked_at != null                              → REVOKED
else if now < valid_from                           → SCHEDULED
else if now >= valid_until                         → EXPIRED
else if uses_consumed >= max_uses                  → EXHAUSTED
else                                               → ACTIVE
```

只有 `ACTIVE` 可用于新预留。`SCHEDULED` 不能提前使用；`EXPIRED`/`REVOKED`/`EXHAUSTED` 一律拒绝。

### 3.3 Reservation（预留）

```
                 ┌──────────────┐
   准入通过 ────▶│   RESERVED   │──── 超时清扫（默认 600s）────▶ EXPIRED
                 └──────┬───────┘
        build 创建成功 ─┤
                        ▼
                 ┌──────────────┐
                 │  COMMITTED   │──── 工作区停止/删除 ────▶ RELEASED
                 └──────────────┘
```

- `RESERVED` 计入“预留”，不重复计入“占用”。
- `COMMITTED` 计入“占用”，不再计入“预留”（互斥转移，同一事务内完成，防止双扣）。
- `RELEASED` 是终止态。`COMMITTED` 不能调用 `reservations/{id}/release`（返回 `409`），
  停止工作区走 `workspaces/{id}/released`：按工作区找到当前 `COMMITTED` 预留，把规格移出占用。
- 同一工作区的重启若规格不变，准入直接复用已 `COMMITTED` 的预留，不重复计账；
  更新规格则在同一事务内释放旧预留、按新规格重新预留，工作区块始终只计一次。
- 超时清扫：`RESERVED` 且 `created_at + 600s < now` → `EXPIRED`，同时写审计 `reservation.expire`。

### 3.4 Home

```
NOT_CONFIGURED ──管理员配置额度──▶ PROVISIONING ──成功──▶ READY
                                        │
                                        └──失败──▶ FAILED ──重试──▶ PROVISIONING
READY ──管理员停用──▶ SUSPENDED
```

只有 `READY ∧ quota.configured` 允许启动工作区；否则 `422 HOME_NOT_READY`（`details.reason` 区分
`not_configured` / `provisioning` / `failed` / `suspended`）。

---

## 4. 配额账本不变量

设用户 `u` 的额度为 `L`，已占用为 `U`，未兑现预留为 `R`。

1. **验收条件**：`U + R ≤ L`，逐维度成立。
2. **互斥**：`RESERVED` 只进 `R`；`COMMITTED` 只进 `U`。`commit` 在同一事务中 `R -= spec; U += spec`。
3. **幂等**：`commit`/`release` 用 `reservation_id` + 目标状态做 CAS；重复调用返回当前状态，不改账。
4. **并发**：准入在 `SERIALIZABLE` 事务内先 `SELECT ... FOR UPDATE` 用户账本行，再判定与写入。
   并发创建同一用户的两个工作区，最多一个成功；另一个返回 `QUOTA_EXCEEDED`。
5. **不变量检查**：任何写操作后断言 `U+R ≤ L` 且各维度非负；违反则回滚并 `500 INTERNAL` + 报警。
6. **Grant 不等于物理容量**：批准只增加“可申请资格”，不预占 GPU；物理不足由 W3 调度/准入返回
   `NO_CAPACITY`，页面必须与 `QUOTA_EXCEEDED` 区分。
7. **对账**：`usage` 上报只更新观测值，不改账本。对账任务比较账本与真实对象，输出
   `ledger_without_object` / `object_without_ledger` / `spec_mismatch`，由管理员处置，不自动扣减。

### 4.1 默认额度（可配置，不照抄需求示例）

首期默认值集中在 `services/lab-policy/internal/policy/defaults.go`，以 `policy_version` 标识：

| 维度 | basic | gpu | advanced |
| --- | --- | --- | --- |
| CPU millicores | 8000 | 24000 | 48000 |
| 内存 bytes | 32 GiB | 96 GiB | 192 GiB |
| gpu_standard | 0 | 2 | 4 |
| gpu_premium | 0 | 0 | 1 |
| max_workspaces | 2 | 4 | 6 |
| scratch_bytes | 20 GiB | 100 GiB | 200 GiB |
| home_bytes | 10 GiB | 20 GiB | 50 GiB |

**这些是首期默认值，不是制度。** 管理员可通过 `PATCH /admin/users/{id}` 覆盖；变更写审计并递增
`revision`。`home_bytes` 与计算等级独立。

### 4.2 资格判定

```
allow(req) =
    authenticated(req)
  ∧ account.active
  ∧ home.ready
  ∧ pool.open
  ∧ ( tierAllows(tier, pool) ∨ activeGrantCovers(subject, pool, spec, workspace) )
  ∧ quotaOk(subject, spec)
  ∧ specWithinSingleWorkspaceBounds(spec)
```

`tierAllows`：

| tier | cpu | gpu-standard | gpu-premium |
| --- | --- | --- | --- |
| basic | ✓ | ✗（需 Grant） | ✗（需 Grant） |
| gpu | ✓ | ✓ | ✗（需 Grant） |
| advanced | ✓ | ✓ | ✓（受额度与租期） |

`activeGrantCovers` 要求：Grant `ACTIVE`、`subject` 相同、`pool` 相同、`spec ≤ max_spec`（逐维度）、
`uses_consumed < max_uses`、若 `workspace_id` 非空则必须匹配、`max_concurrent` 未被占满。

**到期边界**：`now >= valid_until` 即失效（半开区间 `[valid_from, valid_until)`）。时钟统一用服务端
UTC；bridge 不传客户端时钟。测试覆盖 `valid_until - 1s` 与 `valid_until` 两个点。

---

## 5. 对外接口约定

- 前缀 `/api/v2/lab/platform`，与 `/api/v2/lab/cluster` 并列，不冲突。
- 列表端点游标分页，默认 50，最大 200。
- 所有 `POST` 接受 `Idempotency-Key`；同 key 同 body 返回首次结果并带 `Idempotency-Replayed: true`。
- 错误体固定为 `{code, message, request_id, details?, retryable?}`。
- 用户访问他人对象返回 `404`（不泄露存在性）。
- 管理员不能审批自己的申请；违反返回 `403 ACCESS_DENIED`，`details.reason=self_approval`。

### 5.1 错误 → HTTP 映射

| code | HTTP | 何时 |
| --- | --- | --- |
| `UNAUTHENTICATED` | 401 | 无会话 / API key 无效 |
| `ACCESS_DENIED` | 403 | 越权、非管理员、自审批、模板不在允许列表 |
| `NOT_FOUND` | 404 | 对象不存在或不属于调用者 |
| `VALIDATION_FAILED` | 400 | 字段非法、单位越界、时间倒置 |
| `CONFLICT` | 409 | 状态转移非法、重复登记冲突 |
| `IDEMPOTENCY_MISMATCH` | 409 | 同 key 不同 body |
| `APPROVAL_REQUIRED` | 422 | 无默认资格且无有效 Grant |
| `QUOTA_EXCEEDED` | 409 | `U+R+spec > L` |
| `HOME_NOT_READY` | 422 | Home 未就绪或未配置容量 |
| `GRANT_EXPIRED` | 409 | 引用了已过期 Grant |
| `GRANT_REVOKED` | 409 | 引用了已撤销 Grant |
| `STORAGE_UNAVAILABLE` | 503 | 存储后端不可用 |
| `NO_CAPACITY` | 422 | 物理资源不足（调度/池） |
| `RATE_LIMITED` | 429 | 频率限制 |
| `UNAVAILABLE` | 503 | 依赖不可用（DB/存储） |
| `INTERNAL` | 500 | 未预期错误 |

---

## 6. 与 W3 / W1 的内部契约

### 6.1 W3（Kubernetes 执行）

- **只读快照**：`GET /internal/v1/snapshot/{coder_user_id}`，无副作用，不扣额度。
- **期望状态**：`GET /internal/v1/namespace-desired-state/{coder_user_id}`，含单调 `revision`；
  W3 记录已应用 revision，落后则重新投影。
- **准入**：W3 的 webhook 校验 Pod/Job 的 `namespace` 与 binding 一致、`spec ≤ binding.spec`、
  无 `nodeName`/privileged/hostPath/宿主 socket、池选择器与 taint 匹配。判定所需数据来自 binding
  + snapshot，**不**在 webhook 内写库。
- **回报**：`POST /internal/v1/usage` 上报实际对象与规格，服务端只记录观测与漂移。

### 6.2 W1（存储）

- Home 开通任务幂等：`POST /admin/users/{id}/home` 返回 202 + `provision_task_id`；同一用户并发
  只产生一个任务。
- W1 完成后回调登记 `Home` 的 `status/quota/uid/gid/project_id`（内部接口，本版本通过
  `PATCH /internal/v1/home/{coder_user_id}` 预留，见 §7 未决项）。
- W2 不运行任意 root 命令，不自行分配 POSIX/project 身份；身份由 W1 登记，W2 只保存可信结果。

### 6.3 冲突解决

- 账本唯一写入方是 W2。W3 不得另建业务权限表，也不得在准入时扣额度。
- W1 是后端配额与 POSIX 身份的唯一负责人。W2 不重复扣存储额度，只记录 Ready 与有效限额。
- 数据库与 Kubernetes 不构成分布式事务：W2 用预留 + 补偿 + 对账处理，不承诺两阶段提交。

### 6.4 故障策略

| 故障 | 行为 |
| --- | --- |
| lab-policy 不可用 | bridge **fail closed**：拒绝新的受管创建/启动，返回 `503 UNAVAILABLE`；既有运行工作区不受影响 |
| 数据库不可用 | 拒绝新批准、新预留；读取接口返回 `503` |
| 存储不可用 | Home 相关操作返回 `503 STORAGE_UNAVAILABLE`，不放宽权限绕过 |
| 预留超时 | 600 秒后清扫为 `EXPIRED`，写审计 |
| build 创建失败 | bridge 立即 `release`；若进程崩溃，靠超时清扫兜底 |

---

## 7. 未决项（需统筹决策，不影响 v1 冻结）

1. `PATCH /internal/v1/home/{coder_user_id}` 是否由 W1 直接调用，还是经 W3 的 controller 转发。
2. `gpu-premium` 在无硬件期间的 `NO_CAPACITY` 与 `ACCESS_DENIED` 语义：本契约取“池 `open=false`，
   申请返回 `422 NO_CAPACITY`（`details.closed_reason`）”，以便页面区分“没硬件”与“没资格”。
3. 自动强停：首期默认关闭，只写 `pending_reclaim` 审计；启用时经 Coder 生命周期执行，不删 Home。
4. 审计保留期与导出格式（当前只追加，建议 ≥ 180 天）。

---

## 8. 版本与兼容

- 契约版本 `1.0.0`，`GET /meta` 暴露 `contract_version` 与 `policy_version`。
- 新增可选字段、新增枚举值 = 兼容；客户端必须容忍未知枚举值。
- 删除字段、改单位、改语义 = 破坏性，需新前缀与迁移期。
- 数据库迁移只新增表和列，不重命名或删除旧列；迁移可重入（`schema_migrations` 表记录已应用版本）。

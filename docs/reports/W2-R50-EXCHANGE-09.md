# W2 R50 第九轮 · 身份变动同步

源码提交：`1e09f341`。起点 `9586dd86`。仅改 `services/lab-policy/` 与本报告；未修改中央脚本、其他工作树、真实服务、用户数据或生产开关。

## 复跑命令与结果

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence/services/lab-policy
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH \
  GOPROXY=off GOTOOLCHAIN=local \
  LAB_POLICY_TEST_DSN=postgres://labpolicy@127.0.0.1:55434/postgres
go test ./cmd/lab-policy-helper ./cmd/lab-policy-exchange-sync \
  ./internal/exchangesync ./internal/store ./internal/httpapi \
  -run 'Exchange|R50' -count=1
# 全部 ok；内部/exchangesync 2.5s、store 1.8s、httpapi 1.7s
```

测试使用本轮新建的临时 PostgreSQL 16（`tmp-pg/r50c-pg`，55434、随机 schema）和本地 `httptest` Keycloak/Policy HTTP；没有跳过，没有连接真实数据库。

命令开关关闭时实测：

```bash
LAB_EXCHANGE_SYNC_ENABLED=false go run ./cmd/lab-policy-exchange-sync
# {"sync_enabled":false,"status":"disabled",...}，退出 0，不读取 DB、不访问网络
```

`git diff --check 9586dd86 HEAD` 无输出。

## 修改内容

- `internal/store/exchange.go`
  - 增加 `GetExchangeRecordByStorageID`、`GetExchangeRecordByIssuerSubject`（精确 issuer+subject，非用户名/邮箱搜索）。
  - 增加 `ExchangeRevocationFact` 与 `ExchangeRecord.Revocation()`：从既有绑定行派生
    `revoked`、`full_account_disabled`、`account_disabled`、`group_removed`、`manual_revoked`、`scope`。
    `full_account_disabled = !identity_active`；仅退组不会被误报为全账号停用。desired-state 仍是同一行的交付事实来源。
- `internal/httpapi/exchange.go`、`serve.go`
  - 新增只读 `GET /internal/v1/storage/exchange/bindings/{storage_id}`，仅允许 `runtime`、`storage`、`exchange-sync` 服务角色；返回绑定、代次、phase、卷事实及上述撤权事实。
  - 保留现有 `POST /internal/v1/storage/exchange/status`、严格布尔、严格未知字段拒绝和开关行为；现有 API 未破坏。
- 新增 `internal/exchangesync/`
  - `Syncer` 只配置一个受信绑定（`issuer`+`subject`+`storage_id`），无批量、用户名、邮箱或客户端自报 ID 模式。
  - 先读取已有绑定并核对 issuer/subject/storage/claim/namespace/coder，再按精确 Keycloak subject 读取 `enabled` 与授权组。
  - Keycloak 用户接口要求返回精确 `id == subject` 和布尔 `enabled`；组接口按 `first/max` 分页遍历，支持组 path 或 name 精确匹配。
  - 调用 Policy 时强制当前 `expected_generation`；任何写失败/过时代次/接口不可达都不写绑定、不恢复权限。
  - 写后重新读取并核对代次、enabled、identity_active、group_present、manual_revoked、claim/namespace/PVC UID/volumeHandle；只有回读一致才标记 `readback_confirmed`。
  - 结果状态区分 `disabled`、`unchanged`、`synced`、`blocked`，并带 `executed`、`readback_confirmed`、`retryable`、`reason`。
  - `PolicyHTTP` 通过现有内部 HTTP API 写入/回读，不要求同步调用方持有数据库凭据；`StoreBackend` 仅用于临时 PG 隔离测试。
- 新增 `cmd/lab-policy-exchange-sync`
  - 默认关闭；`LAB_EXCHANGE_SYNC_ENABLED` 必须严格为 `true` 才执行。关闭时直接输出 disabled，不打开数据库、不访问 Keycloak/Policy。
  - 每次只同步配置的单一账号；运行一次后退出，可由 Job/CronJob/编排任务调度，不常驻扫描其他账号。
- 新增测试：
  - 禁用/配置关闭无动作、绑定边界；账号禁用、分页组、重复投递、重新启用仍 revoked、显式 restore 后仍 pending、旧代次拒绝；仅退组；手工撤权；超时重试；并发；Keycloak subject 不匹配；其他账号不变；Policy HTTP 与开关关闭不写；撤权事实只读接口角色限制。
  - 覆盖账户禁用（`full_account_disabled`/`account_disabled`）、仅退组（`group_removed`）、手工撤权（`manual_revoked`）与接口不可达的错误分类。

## 接线说明

同步调用方环境变量：

- `LAB_EXCHANGE_SYNC_ENABLED=true`：默认 false，严格布尔。
- `LAB_EXCHANGE_SYNC_POLICY_URL`（或 `LAB_POLICY_INTERNAL_URL`）：Policy 内部地址。
- `LAB_EXCHANGE_SYNC_POLICY_TOKEN`：映射到 Policy `exchange-sync` 角色的服务令牌；调用现有 status 接口和新的只读回读接口。
- `LAB_EXCHANGE_SYNC_ISSUER`、`LAB_EXCHANGE_SYNC_SUBJECT`、`LAB_EXCHANGE_SYNC_STORAGE_ID`、`LAB_EXCHANGE_SYNC_GROUP`：唯一受信绑定和授权组（组 path 以 `/` 开头，或组名）。
- `LAB_EXCHANGE_SYNC_KEYCLOAK_ADMIN_URL`：例如 `https://keycloak.example/admin/realms/<realm>`。
- `LAB_EXCHANGE_SYNC_TOKEN` 或 `LAB_EXCHANGE_SYNC_TOKEN_FILE`：Keycloak admin bearer token；生产应由可轮换 Secret/令牌刷新机制提供，不能把静态 token 写入代码或报告。
- `LAB_EXCHANGE_SYNC_TIMEOUT_MS`：默认 5000，范围 1..120000。

下游读取：

- `GET /internal/v1/storage/exchange/bindings/{storage_id}`，授权角色 `runtime`/`storage`/`exchange-sync`；返回 `revocation` 事实和当前绑定状态。
- `GET /internal/v1/runtime/desired-state` 仍是交付主来源；同步只复用同一绑定行，不创建第二份 desired-state。同步调用方不读取用户名/邮箱，也不接受调用方传入绑定。
- 等待联调：将 `exchange-sync` 令牌放入现有 Policy 服务令牌映射；以专用 Deployment/Job 挂载 Keycloak token Secret；正式开关默认保持关闭，单账号验收前只配置一个 `(issuer,subject,storage_id,group)`。

## 真实与模拟边界

- Keycloak 使用本地 `httptest` 模拟真实 Admin API 路径与分页响应；Policy 使用本地 `httptest` 运行真实 Handler + 临时 PG；未使用真实 Keycloak、正式 Policy、真实账号或凭据。
- 未验证真实 Keycloak 管理员令牌刷新、实际组命名、真实 Policy 网络超时/TLS、W1/W3/W4 全链路禁用/退组动作、备份和清退联动。
- `go test ./...` 在本轮共享临时库的重跑中遇到既有 migration `0030_extra_gpu_cards.sql` 重复列失败（不是本轮改动路径）；本轮验收使用上述指定包定向回归并全部通过，未将全包运行结果作为本次成功依据。

## 风险与回退

- 风险：Keycloak admin 读失败不会自动重新授权，但可能让撤销同步延迟；调用方需要告警并重试。组分页有上限保护；Keycloak 返回的 `id` 不等于绑定 subject 时直接阻塞，不做用户名/邮箱回退。Policy 侧 `full_account_disabled` 只表示 Keycloak 账号 `enabled=false`，不等于所有关联服务已停机，W3/W4 仍需消费撤权事实执行挂载/会话清退。
- 回退：将 `LAB_EXCHANGE_SYNC_ENABLED` 置回 `false`（默认）即停止同步，不删除绑定、PVC/PV、Longhorn 卷、备份、home、Documents 或用户文件；需要恢复权限时必须显式使用独立 `exchange-restore` 路径，不能通过同步自动恢复。源码提交 `1e09f341` 可单独回退；新增 GET 读取接口为 additive，旧 status API 保持兼容。

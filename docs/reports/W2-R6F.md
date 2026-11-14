# W2 R6F：共同参数、身份证据、可消费配置与恢复核验

分支 `worker/w2-round6-fixes`，基线 `coordination-round6-review-v1`（`b6fc8e2`）。
未执行 root、集群写、真实 DB 恢复/迁移、Secret 创建、Keycloak 配置。

## 1. 已关闭

### 1.1 与共同参数一致

- 内部：`http://coder.lab-coder-official.svc.cluster.local:3000`，校验 `<service>.<namespace>.svc.cluster.local` 且端口等于 `coder.port`。
- 公开 origin：`https://coder-candidate.lab.internal`；`:443` 与省略等价（`origin_of` 规范化）。
- app wildcard：`*.apps.coder-candidate.lab.internal`；允许嵌套应用子域，不再拒绝。
- AllowedOrigins 必须等规范化后的公开 origin；仍拒绝 userinfo、path、query、通配 origin、不受信主机。
- 监听 8099/8100、Coder namespace/service/3000、provisioner 身份均进入配置与渲染。

### 1.2 假 ID 与身份证据

新增 `identity_evidence`：`verified`、`verification_ref`、`verified_user_ids`、`verified_template_ids`。
- 模板与 bootstrap admin 必须在该白名单；
- 共享示例 UUID（1111…/2222…/3333… 等）无条件拒绝；
- 只切 example 的 `environment/production_ready` 仍会被内部地址/证据校验拒绝。

### 1.3 可消费配置

- `coder.read_token_secret` 只读 token 进入 Policy 配置（`LAB_POLICY_CODER_TOKEN`）。
- 渲染 `policy.env` 只含非敏感值与 `secretKeyRef:` 标记；`deployment.patch.yaml` 使用原生 `secretKeyRef`。
- 跨 namespace Secret 明确拒绝；要求 Secret 预建在 Policy namespace（含从 Coder namespace 复制只读 token 的说明）。
- 三角色 token 改为 `LAB_POLICY_RUNTIME_TOKEN`/`STORAGE`/`PROVISIONER`（main.go 已支持分开注入）。
- 镜像 digest 缺失时 `summary.deployable=false` 且不生成 deployment patch，不称可部署；示例中 policy/resources digest 为空即保持 blocked。

### 1.4 seed 与管理员

- SQL 字符串统一 `''` 转义；含中文与 `Lab's CPU` 的显示名在隔离 PG 实测可执行。
- seed 写入 `subjects` + `platform_admins`（source=bootstrap），池/模板/批准规则用真实列回读。

### 1.5 恢复核验

`verify-candidate-db.py` 改为逐表 `to_jsonb` 全列比较，覆盖 `subjects/platform_admins/budgets/ledger/homes/workspace_bindings/reservations/grants/pool_templates/audit_events/namespace_status`。
- 忽略恢复时会变化的 `created_at/updated_at/occurred_at/observed_at/registered_at`，其余字段与关联全部比较。
- 自测：随机库名、`try/finally` 只清自己创建的库；基线一致，改 `homes.uid` 与 `ledger.reserved_gpu_standard` 后检测到 `homes,ledger` 漂移。
- 错误信息不回显 DSN。

## 2. 实际执行

| 命令 | 退出码/结果 |
| --- | --- |
| `python3 validate_candidate.py --check candidate.example.yaml` | 1（review 示例，预期拒绝） |
| `python3 -m unittest test_validate` | 通过（20 项） |
| `python3 scripts/verify-candidate-db.py --self-test` | 0，`detected drift in homes,ledger` |
| `r6-candidate-probes.py --section config` | 前 3 项 PASS；第 4 项探针自身矛盾（见下） |
| `r6-compat.py`（官方回环） | 0，登录 201、Cookie/CSRF、5 位既有哈希等断言通过，token 已脱敏 |
| `go test ./...` + `go vet` | 通过 |

统筹 config 探针第 4 项先用未修正的 example 调 `validate` 并期望成功，而第 1 项又要求同一对象被拒绝；两者冲突。我保留严格校验，未改探针；用 `test_validate.py` 与独立渲染覆盖了 seed 转义与恢复检测。

## 3. 鉴权矩阵更正

Premium service account 失败不等于没有只读 token。统筹实测并复核：普通账号可 mint
`workspace:read,template:read,user:read` scoped token（201），读取 workspaces/user 200，
建号被拒 404；`all` scope 建号 201。结论改为：**专用普通账号 + 受限 scopes 可行**，
保管/轮换/撤销按普通 API key 生命周期；不申请 owner 全权限 token。

## 4. 未完成 / 待联合验收

- 真实 Secret 创建、集群渲染 apply、真实备份恢复。
- IdP+OIDC 五字符方案见 `W2-AUTH5-EVALUATION.md`（仅评估与本机证据）。
- 用户名/免邮箱统一适配与旧账号迁移仍需联合验收。

## 5. 提交与证据

- commit 见本轮分支 HEAD。
- `services/lab-policy/target/r6-compat/results.json`（忽略目录）。

# W2 R6J：渲染一致性与恢复核验

分支 `worker/w2-round6-joint`，基线 `coordination-round6-joint-review-v1`（`7ebe39a`）。
未执行 root、集群写、真实 Secret/DB/备份、网关切流。

## 1. 配置单元与探针

- 产品测试更新为最终规格：嵌套应用 hostname 合法、`secretKeyRef:` 标记、规范 origin；
  原 2 个失败断言改为正确期望，负例保留。`python3 -m unittest test_validate` → **20/20 通过**。
- `r6f-candidate-probes.py --section config` → **16/16 通过**（exit 0），包括：
  - policy.env 与 deployment.patch 的 `LAB_POLICY_CODER_PORT` 同为 3000；
  - patch 固定 `registry.../lab-policy@sha256:…`，summary deployable=true；
  - 中文/单引号 seed、独立 platform_admin；
  - admin/budget/binding-template/reserved-GPU/pool-lease/desired-revision/Home 注册时间逐项漂移检测；
  - 审计 canary 不出现在差异输出；DSN 密码与 sslmode 原样传给 psql；
  - `:443` 渲染为省略端口的 origin；blocked 时不残留旧 patch。

## 2. 渲染

`runtime_env()` 是 `policy.env` 与 `deployment.patch.yaml` 的唯一来源：Coder 3000、
公共/内部监听、provisioner、Resources、三角色 token、bootstrap admin 全部进入两者。
patch 使用原生 `secretKeyRef`；镜像缺失时删除旧 patch 并 `deployable=false`。

## 3. 恢复核验

`verify-candidate-db.py`：

- 覆盖 `subjects/platform_admins/budgets/ledger/homes/workspace_bindings/reservations/grants/resource_pools/pool_templates/access_requests/usage_reports/observations/storage_tasks/desired_revision/idempotency_keys/audit_events/namespace_status`。
- 逐行 SHA-256 比较，差异只输出表名/行数/哈希，不打印 `audit.old_state` 等原文。
- psql 以完整 DSN 作为单参数调用，保留密码、sslmode、CA 等 libpq 选项。
- `--self-test` 随机建库 → 迁移 → seed → **pg_dump 恢复到另一个随机库** → 比较一致；
  再改 `homes.uid`、`homes.registered_at`、`ledger.reserved_gpu_standard`，检出 `homes,ledger`。
  结束在 finally 只删除本次创建的库。

## 4. 分角色 token

`parseTokens` 支持 `LAB_POLICY_RUNTIME_TOKEN/STORAGE/PROVISIONER`，保留 combined；
同一 token 跨角色、同一角色两个不同 token 均报错。新增 4 项测试通过；全量 Go test/vet 通过。

## 5. 未完成

- 用渲染出的 Deployment 启动实际 Policy 回环并验证 3000 投影：本轮未执行（需要把 patch
  合成到完整 Deployment 并注入测试 Secret；未做，不声称通过）。
- AUTH5：见 `W2-AUTH5-EVALUATION.md`；本机独立 IdP 的下载/启动尚未完成。
- 受限 scoped token 的“非空 workspace/build/parameters”正例：需模板与 provisioner，
  本轮无可用模板，未执行。

## 6. 命令与证据

| 命令 | 结果 |
| --- | --- |
| `python3 -m unittest test_validate` | 20/20 |
| `r6f-candidate-probes.py --section config` | 16/16，exit 0 |
| `verify-candidate-db.py --self-test` | `detected drift in homes,ledger`，exit 0 |
| `go test ./...` + `go vet` | 通过 |

证据在忽略目录 `target/`；报告不含凭据。

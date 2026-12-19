# W2 R50 第二轮 · Policy 到真实启动助手

源码提交：`ca10843f`。起点 `cfc45c4f`。仅改 `services/lab-policy/` 与本报告；未修改中央脚本或其他工作树。

## 复跑命令与结果

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd services/lab-policy && \
  LAB_POLICY_TEST_DSN=postgres://labpolicy@127.0.0.1:55433/postgres \
  go test ./cmd/lab-policy-helper ./internal/store ./internal/httpapi -run 'Exchange|R50' -count=1 -v)
# HelperExchangeOutputKeys / HelperExchangeNonReadyIsFalseAndEmpty /
# HelperRejectsIncompleteReadyExchange: PASS
# R50ExchangeDecisionConstraintsAndRevision /
# R50ExchangeLifecycleDesiredAndConstraints /
# R50ExchangeUniqueIdentityAndConcurrentImport: PASS
# R50ExchangeHTTPStrictStatusAndObservation: PASS

cd /tmp
bash /home/jay1an/coder/development/scripts/review/r50/combine.sh Joint.test_helper_output_keys
# Ran 1 test ... OK
```

`LAB_POLICY_TEST_DSN` 指向本轮全新临时 PostgreSQL 16（`tmp-pg/r50b-pg`，55433），没有跳过测试；未连接现场数据库。

## 修改

- `cmd/lab-policy-helper/main.go`：
  - admission HTTP 响应新增可选 `exchange` 解码（storage_id/claim/posix_uid/capacity_bytes/generation/phase）。
  - 仅当 Policy 返回的 exchange `phase == "ready"` 且 storage_id 为 32 位小写 hex、claim 为 `exchange-<storage_id>`、generation > 0 时，输出：
    - `exchange_ready = "true"`
    - `exchange_claim = "exchange-<storage_id>"`
    - `exchange_storage_id = "<storage_id>"`
    - `exchange_generation = "<generation>"`
  - 无绑定、pending、revoked、开关关闭以及被降级的记录统一输出 `exchange_ready="false"` 且其余三项为空字符串；不信任用户输入或 Terraform 参数传入的绑定。
  - ready 记录字段不完整/不一致时拒绝 helper（fail closed），不生成可挂载字段。
- `internal/httpapi/internal.go`：
  - `/internal/v1/workspaces/admit` 响应新增脱敏 `exchange` projection（pending/ready/revoked）；
  - admission decision constraints 与 desired state 同样带有 optional exchange；未绑定用户保持原响应形状。
- `internal/httpapi/exchange.go`：
  - 开关关闭（`ExchangeEnabled=false`）时，desired state / decision / admit 中的 exchange 被降级为 `revoked`，不再下发 ready 授权；
  - 管理列表与管理员撤权路径在开关关闭时仍可用，确保已有挂载可被安全撤销；import/status/observation/restore 在关闭时拒绝；
  - 保留原有 `storage` 观察值和六字段/严格布尔校验、独立 `exchange-restore` 角色。
- 新 helper 样例：`cmd/lab-policy-helper/r50samples/exchange_helper_outputs.json`，覆盖 no_binding、pending、ready、revoked、disabled_switch、stale_generation 的四个字符串键。
- 保持 W1 扁平 observation JSON、现有 migration 和 `DesiredStateUser.Exchange` / `Constraints.Exchange` 结构不变。

## 对接产物

- W3 可直接消费 helper 外部数据源的四个字符串键；无授权时 false/空值，不产生挂载字段。
- W3/W4 的 desired/constraints 仍使用 `exchange`（storage_id、claim、posix_uid、capacity_bytes、generation、phase、pvc_uid、volume_handle），不暴露路径或密钥。
- 原 R50 两人夹具和投影样例仍位于 `services/lab-policy/internal/store/r50samples/`；新增 helper 样例路径如上。

## 真实与模拟边界

- 本轮只运行本地隔离 Nextcloud/Policy 无关的 Go 测试、真实编译的 helper 子进程和本地 httptest 模拟 Policy HTTP；未运行真实 W1、W3、W4 联调、真实集群、Longhorn、NAS、Nextcloud、现场账号或凭据。
- 中央 `combine.sh Joint.test_helper_output_keys` 通过只证明字段契约与固定夹具可通过；不代表真实调度、挂载或备份验收。
- 开关关闭时响应降级为 revoked，但数据库绑定记录不会因读取自动改写；管理员撤权接口仍可显式持久化撤权。生产关闭开关后如需永久拒绝，必须执行撤权并保留卷。

## 未测边界/遗留

- 未验证 W3 实际挂载/卸载和 W4 网盘会话在 revoked/开关关闭后的真实行为；未验证真实 Longhorn PVC/PV 观察值、配额、双节点调度、备份恢复、网络策略。
- 未验证真实 W1 observation 与 helper 端到端时空卷/错代次/查询错误的现场表现；helper 已有真实子进程 + 本地模拟 HTTP 回归。
- 开关关闭时的持久化行为如上说明；不把模拟测试当作现场验收。

## 回退

关闭 `LAB_POLICY_EXCHANGE_ENABLED` 并向 W3/W4 下发 revoked 降级；管理员可用撤权接口保留安全撤权路径。回退不删除 exchange 行、Longhorn 卷、home 或个人盘；如需完全移除迁移/表须经中央审批并先确认无绑定/卷引用。保留现有 0032 迁移与 W1 扁平 observation 格式，旧用户和公共库/论文/非试点行为不变。

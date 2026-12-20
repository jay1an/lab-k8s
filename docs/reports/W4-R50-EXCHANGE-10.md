# W4 R50 第十轮：清退确认证据和完成重放

日期：2026-12-20。源码提交 **`f20b766b`**；起点 **`bc7b34d9`**。只读参考中央
`aaf6be42`、`COORDINATOR-R50-REVIEW-09.md`、`scripts/review/r50/edges09.py`、
`joined09.py` 及本轮共同约定。只改 `deploy/coder-candidate/r50/cloud/` 与本报告；
未改中央测试、W1/W2/W3、论文、门户或其他对象，未操作真实集群、账号、NAS、正式
凭据或发布。

## 修复

### 1. 清退证据严格校验

- `_retired_evidence` 不再以 truthy 判断存在标志：`deployment_present`、
  `service_present`、`auth_secret_present` 必须**显式布尔 `false`**；
  `pods_holding_claim` 必须是非布尔整数 `0`。缺失字段、`null`/未知值、布尔计数、
  额外未知字段、读取异常和超时均不能确认。
- 同类观测同步收紧：
  - `confirm_disabled`：`desired_replicas`/`ready_replicas` 必须是非布尔整数且匹配，
    `old_credential_statuses` 逐项必须是非布尔整数并覆盖全部期望副本；额外未知
    字段、`null`、错误类型不确认。
  - `confirm_account_disabled`：`disabled` 必须严格 `true`，旧会话状态逐项必须是非
    布尔整数 401/403，`other_session_status` 类型严格；未知字段不能确认。
  - mount 记录的用户/组/配置/存储类型、`mount_point`、`mount_id` 等也改为严格检查；
    同名换 mount id 仍按冲突处理。
- `_load_auth` 继续校验禁用 auth 的 identity、generation、username 与 hash；未完成
  撤销仍必须证明旧 DAV 凭据被实际服务拒绝，不能只凭 UID、挂载存在性或 `null` 证据
  放行。

### 2. 已完成事件安全幂等重放

`revoke` 的锁内顺序改为：读取并校验当前 plan/grant/generation/volume/namespace →
读取或创建 journal → 校验当前工作负载状态 → 再决定是否需要旧密钥。

- **已完成事件**：先验证 plan 仍为 revoked、auth 文件为禁用代次、活跃控制侧凭据
  不存在、当前没有目标/替换 mount、Deployment/Service/auth Secret 均不存在且
  `pods_holding_claim=0`。全部通过后直接返回 `complete`：不重新发布 Secret、不
  重复删除 mount、不重复清退 DAV、不要求恢复旧密钥。`purge_old_credentials=true`
  已清掉快照凭据后再次执行同一事件不会再在旧凭据加载处报 Conflict。
- **已清密钥但未写 complete**：若 journal 尚未 complete，但当前 DAV 已严格退休、
  mount 已不存在、auth 为禁用代次且无活跃凭据，可从当前只读状态收尾；无需旧密钥。
- **实际清退成功但回执丢失**：首次确认 DAV 退休的回执丢失后，job 进入 attention；
  后续同 grant 会先读取当前状态，确认 DAV 已退休后安全完成，不重复 retire/publish/
  delete。
- **替换挂载**：已完成事件或未完成事件遇到同一用户同名但不同 mount id、或不同配置
  的挂载时一律 `Conflict`，不删除新对象。
- **重授权/旧代次**：plan 进入新代次 active、换卷、换 PVC UID、identity/namespace/
  host/root 变化或 job 属于另一 grant 时，在适配器写入前 `Conflict`，旧事件不影响
  新授权。
- **不弱化未完成证据**：只要 DAV 仍可能存在，就仍加载旧凭据并验证 Secret/实际副本
  拒绝；旧凭据已清但 DAV 仍可能持卷时抛 `Conflict`，不会仅凭 plan 或 auth 文件完成。
- `purge_old_credentials` 仍为显式参数（默认 false）。默认保留快照以支持受控回退；
  清密钥后的安全重放不要求旧密钥。终态清除后旧代次不可恢复。
- 新增最小权限/严格证据和重放说明到 README；生产适配器接口不变。

## 验收结果

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd deploy/coder-candidate/r50/cloud && bash test-local.sh)
git diff --check bc7b34d9 HEAD
```

- `test-local.sh`：退出 **0**；Python **40 tests OK**，耗时 **58.082 秒**。
  - 原有 32 项回归全部通过（含真实隔离 Nextcloud 双向、撤权、rollback、Documents
    和全账号旧会话）；新增 8 项为重放、严格证据、丢失回执、替换挂载、重授权与
    不弱化证明。
- Go：**18 个测试全部 PASS**；`go vet ./...` 退出 **0**；`gofmt -l` 无输出。
- `test_revoke.py`：**20 项全部通过**；`test_nextcloud.py` 隔离 Nextcloud 通过；
  首次读取 200，显式 refresh **0.242 秒**。
- 中央 `edges09.py` 的 W4 两项在本模块回归中复现通过：
  - `purge_old_credentials=True` 后同事件再次执行返回 complete，`retire_calls` 未增加；
  - 三个存在标志为 `null`、计数为 0 的退休证据返回未确认。
- `git diff --check bc7b34d9 HEAD` 在报告提交后最终复跑，退出 **0**。
- 本轮按约定未运行中央完整 edges/joined、真实集群、真实 Secret 投射或跨树合流。

## 未覆盖事项与剩余风险

- 生产 Kubernetes/HTTP/OCC 适配器仍未在仓库内实现；当前用注入接口、合成适配器和
  隔离 Nextcloud 验证。真实 Secret 投射、Pod/ReplicaSet 清退回执、实际 mount 替换
  和真实 DAV 不再持卷仍需统筹现场复验。
- 旧的 generation 快照默认保留，其中可能含 `nextcloud-credential.json` 明文控制器
  凭据（0600）；`purge_old_credentials=true` 会清除快照 auth/credential 但不可恢复。
  清密钥后的重放已验证，但生产快照保留策略仍需明确审批。
- `full_account_disabled` 由 W2/W3 的 desired-state 接口提供；W4 只接收显式
  `full_account` 布尔，默认 false，未把 W2 字段自动接入本模块。
- 中央本轮 W1/W2/W3 的五项阻断与现场复验不在本次 W4 修改范围；W4 只验证自己的
  W4 edges 两项及原有模块回归。
- 未在真实正式 Nextcloud、真实账号或生产 CA 上验证；所有 Nextcloud 数据为临时
  SQLite/合成 `nc-1`/`nc-2`。

## 回退方式

1. 代码回退：`git revert f20b766b` 并回退本报告提交。回退只恢复上一版本模块，不
   重新启用已撤销凭据、不删除旧快照凭据，也不能影响已完成的旧代次安全事实。
2. 现场撤销是终态：保留 `exchange-<storage_id>` PVC、PV、`files`、home、
   Documents 和备份；不要回退 auth Secret 或重新挂载已撤销 mount。若已执行
   `purge_old_credentials=true`，旧快照凭据不可恢复，只能走新 generation 授权。
3. 重授权必须使用新代次、重新生成凭据、重新 apply `files_external` 并重新确认
   用户/卷/身份；失败不得自动重新授权。替换 mount 或旧 job 只应报冲突，不能写入
   新对象。
4. W1/W2/W3 的卷、撤权事实和工作区停机由各自流程负责；W4 不删除非 Cloud 对象。

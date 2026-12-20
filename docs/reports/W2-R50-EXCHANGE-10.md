# W2 R50 第十轮 · 投影全账号禁用事实

源码提交：`aa95b5d2`。起点 `fcbde8a9`。只改 `services/lab-policy/` 与本报告；未改 W3、中央脚本、真实服务或全局账户状态。

## 复跑命令与结果

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence/services/lab-policy
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH \
  GOPROXY=off GOTOOLCHAIN=local \
  LAB_POLICY_TEST_DSN=postgres://labpolicy@127.0.0.1:55435/postgres
go test ./internal/store ./internal/httpapi ./internal/exchangesync \
  -run 'Exchange|R50' -count=1 -v
# 三个包全部 PASS；无跳过
```

测试使用本轮新建临时 PostgreSQL 16（`tmp-pg/r50d-pg`，55435、每进程随机 schema），未连接真实数据库/集群。

## 实现

- `store.ExchangeProjection` 增加 `FullAccountDisabled bool json:"full_account_disabled"`。
- `DesiredStateSnapshot` 的同一 SQL 查询增加 `e.identity_active`，投影值严格取
  `identity_active != true`（明确的否定；字段缺失时为 false，不从 phase、组状态或人工撤权推断）。
- `Decide` 的 exchange constraint 同步使用 `!ex.IdentityActive`，使 desired/constraint 同源。
- 不修改 subjects/status 等全局账户字段，也不改现有 phase、enabled、generation 或卷字段。
- 无绑定用户不生成 `exchange` 对象；旧 JSON 缺少该字段时 Go bool 默认 false，保持兼容。
- `r50_exchange_projection.json` 样例补充 `full_account_disabled:false`。

## 回归覆盖

- 临时 PG + 真实 JSON 编解码：`TestR50ExchangeDesiredFullAccountDisabledProjection`
  - ready 代次 1：`full_account_disabled=false`；
  - Keycloak 全账号禁用后：`true`、phase=revoked、代次 2，且 user.status 保持原值；
  - 仅活跃退组：`false`、phase=revoked、代次 3；
  - 手工撤权（身份活跃）：`false`；
  - 重新启用/组恢复但未显式 restore：仍 revoked，不自动恢复；
  - 同事件重放/旧代次不升代；
  - 独立解码器（按 W3 desired.Exchange 形状）从实际 JSON 读取 phase/generation/full_account_disabled 成功；
  - 未绑定用户 JSON 中没有 exchange 对象。
- HTTP 回归：`TestR50ExchangeDesiredFullAccountDisabledHTTP`
  - 调用真实 `/internal/v1/runtime/desired-state` HTTP 路由，覆盖 ready、全禁用、活跃退组、手工撤权、重新启用不恢复及无绑定用户无变化。
- 既有 exchangesync 测试继续覆盖禁用到 `Revocation().FullAccountDisabled=true`。

## W3 联合解码确认

- W3 的 R50-10 任务明确要求解码 `users[i].exchange.full_account_disabled`；W2 输出字段严格遵循该约定，为 desired-state JSON 中 exchange 对象内的显式布尔字段。
- 当前 W3 树的 `desired.Exchange` 结构（HEAD `975b6cea`）尚未加入该字段；该改动属于 W3 的 R50-10 范围，不在本提交修改。W2 已用独立 W3 形状的 JSON 解码测试确认新增字段是 additive、可由独立结构读取；待 W3 加入字段后由统筹做联合验收。

## 未覆盖与边界

- 未运行真实 Keycloak、真实 W3 Controller/Admission、真实集群、用户数据、Longhorn 或 SSH/生产环境。
- 未验证 W3 按该字段实际触发 Coder 暂停、工作区停止或准入拦截；由 W3/统筹完成。
- `full_account_disabled` 仅反映受信 `identity_active` 的反值，不等于 W3/W4 实际挂载、DAV 会话或工作区已经全部停用；仍需下游按各自撤权流程执行并回读。
- 未改变全局账户暂停语义，也未为交换盘更新修改 subjects/status。

## 回退

源码提交 `aa95b5d2` 可单独回退。移除新增 JSON 字段不影响旧数据库、绑定、PVC/PV、Longhorn 卷、备份、home、Documents；无绑定结构保持原样。回退后 W3 对旧 JSON 的兼容行为不变，仍不能把退组或手工交换盘撤权推断为全账号禁用。

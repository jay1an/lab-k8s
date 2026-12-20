# W4 R50 第十三轮：避免旧计划卸载同名新挂载

日期：2026-12-20。源码提交 **`ecea1a39`**；起点 **`70cbe80f`**。中央只读参考
`0974e426`、`AGENTS.md`、`CONTRIBUTING.md`、`docs/STATUS.md`、
`COORDINATOR-R50-REVIEW-12.md`、`scripts/review/r50/single12.py`。只修改
`deploy/coder-candidate/r50/cloud/` 与本报告；未改中央、其他工作树、QA、W1/W2/W3、
模板、论文或门户，未截图、未操作真实集群、账号、Secret、NAS，未 sudo/发布/推送。

## 1. 受控挂载绑定与删除保护

- 新增 `tools/mount_binding.py`，apply 只在 OCC 创建并回读到唯一真实 mount 后写
  mode-0600 的 `nextcloud-mount.json`。绑定包含：受控 mount ID、绑定用户、真实
  storage 类型、backend、host/root、HTTPS/auth 类型、无组、`plan_generation`、
  `binding_generation`、可信 plan 身份/卷记录及其摘要；单账号还绑定
  `single-account.json` 摘要。凭据不进入绑定。
- `nextcloud_external.apply` 在创建前核对已有绑定/同名用户 mount，创建回执丢失时
  重新读取 OCC；只有回读到唯一、精确的 mount 才建立绑定。创建结果不唯一、回执
  后无匹配或创建失败时不删除其它 mount；无法持久化绑定时会尽力清理刚创建的精确
  mount，而不是留下无绑定对象。
- `nextcloud_external.remove` 必须先通过绑定、plan 模式/代次、plan 身份/卷、
  `single-account.json` 摘要及 `backend`/host/root/user 核对，再核对实际 OCC 回读的
  mount ID 唯一、专属用户、无组、password auth、HTTPS、精确后端、host/root。绑定
  缺失、普通 DAV 同 ID 替换、同名同目标新 ID、重复 ID/同名挂载、用户组变化、
  新授权或任何不确定字段都拒绝 delete 和 scope revoke。
- scope 撤销只发生在确认旧 mount 已删除且同一用户没有其它 remaining/global/组
  mount 占用后；删除回执丢失后回读确认目标已消失再重试。相同授权已清理后的
  remove 重放不写 OCC 对象，保留绑定用于幂等核对。delete 引发同名替代时在撤销
  scope 前停止。
- `nextcloud_external adopt --state ... --mount-id ...` 是旧状态的 fail-closed 迁移
  路径：只在显式核对唯一实际 mount 后写同等绑定，不 delete、不 revoke。旧状态没有
  `nextcloud-mount.json` 时不会按挂载名猜测删除。
- Nextcloud app 的 `StorageDeletedEvent` 监听改为仅在没有剩余对该用户生效的 scoped
  mount 时自动撤销 scope；`nextcloud_external.remove` 仍做独立检查。这样
  `exchange_revoke` 通过普通 OCC delete 删除旧 mount 时也不会撤掉替代/新授权的
  scope。

## 2. 撤权编排的后端区分

- `exchange_revoke` 的 grant 增加 `backend`，从 plan 的
  `nextcloud.nextcloud_backend` 读取；`_plan_matches` 同步校验 backend。普通旧
  plan/旧 journal 没有该字段时按 `dav` 兼容，R50-12 旧 journal 缺 `backend` 时按
  当前已核对 plan 补全后比较同一 grant。
- `_mount_state` 不再使用 `"DAV" in storage` 子串判断：按实际 OCC 回读类型精确识别
  `OC\Files\Storage\DAV`（及旧中央回读取别名 `OCA\Files_External\Storage\DAV`）
  和 `OCA\LabExchangeDav\Storage\ExchangeDAV`，并要求目标 mount 的用户、无组、
  password auth、HTTPS、host/root、backend 全部匹配。普通 DAV 同 ID 替换定向
  backend 现在抛 `Conflict`。
- 单账号 `revoke` 必须先有与 plan generation、可信 plan 身份/卷、单账号 artifact
  摘要、mount ID、backend、host/root 匹配的绑定；绑定缺失直接停止，不调用适配器。
  双人旧 plan 无绑定仍兼容，已有绑定则校验；同名新 ID、重复、新授权、组变化、
  删除回执丢失后的同一 grant 重试、已完成重放均保留。旧 journal 缺 backend 的补全
  不会改变其它 pinned 字段，错 grant 仍拒绝。
- 实际隔离 Nextcloud 测试在
  `allow_local_remote_servers=false`、`verify=true` 下覆盖了单账号
  `nextcloud_external.remove`、rollback 后重新 apply、`exchange_revoke`（OCC
  delete 经 app 监听撤 scope）、`nc-2` 对照、Documents/共享库保留，以及有剩余
  scoped mount 时保留 scope。测试只用临时 CA、SQLite、Nextcloud、数据和本地 DAV；
  R50-12 的 `W4_EXCHANGE_TEST_RESOLVE` 仍是唯一测试解析映射，生产不设置。

## 3. 新增/调整测试

- `test_mount_binding.py`（新增，13 项）：合成 OCC 覆盖 apply 写绑定、正例 remove、
  missing binding、普通 DAV 同 ID、同名新 ID、重复、组变化、新授权、剩余不同名
  mount 保留 scope、create/delete 回执丢失、adopt、双人旧状态 adopt；异常路径断言
  没有 delete 和 scope revoke。
- `test_revoke.py`（20→30 项）：增加单账号绑定撤权正例/完成后重放、missing binding
  在适配器前停止、普通 DAV 同 ID、同名新 ID、重复、组变化、错误 auth/HTTPS、新授权、
  删除回执丢失重试；旧 journal 缺 backend 续作与双人旧无绑定路径继续通过。
- `test_nextcloud_targeted.py`（2 项）：隔离 Nextcloud 34 真实 apply/remove/
  rollback/re-apply/exchange_revoke，全程全局本地访问关闭；增加剩余 scoped mount
  的 app 监听保护测试。对照用户、Documents、共享库仍可读。
- `single12.py` 中央四项全部通过（此前 `test_replaced_mount`、
  `test_journal_backend_drift` 两项失败现在通过）；未改中央脚本。

## 4. 验收结果

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint
python3 -IB /home/jay1an/coder/development/scripts/review/r50/single12.py "$PWD"
(cd deploy/coder-candidate/r50/cloud && bash test-local.sh)
```

- 中央 `single12.py`：**4 tests OK**（`test_lifecycle`、`test_journal_different_id`、
  `test_journal_backend_drift`、`test_replaced_mount`）。
- `test-local.sh`：退出 **0**；Python **73 tests OK**，耗时 **159.595 秒**；Go package
  测试通过；全量 app PHP `php -l` 通过；`go vet ./...` 退出 **0**；
  `git diff --check 70cbe80f HEAD` 无输出。
- 中央补测的旧失败根因已消除：旧撤销 mount 的选择从“名称+用户”改为可信绑定 ID/
  身份/代次；`_mount_state` 不再以 DAV 子串判断后端。
- 本轮未运行中央完整 edges/joined、真实集群、真实生产 Nextcloud、真实 CA/代理或
  真实账号；所有临时实例和 DAV 数据均已清理。

## 5. 旧状态兼容

- 双人旧 plan 没有 `nextcloud-mount.json`：`exchange_revoke` 仍按 `dav` 缺省兼容，
  已有同 ID、同名新 ID、完成重放和旧 journal 行为继续通过；如果存在绑定则同时
  校验。R50-12 旧 journal 缺 `backend` 时可补全后继续同一 grant。
- 单账号旧状态没有绑定：所有删除/撤权路径 fail closed；实际 mount 仍存在时用
  `adopt --mount-id` 在人工核对后建立绑定，再 remove/revoke。这样不会把“记录缺失”
  误当成可删除许可。已经完全没有 mount 的旧单账号状态没有可核对的实际 ID，不能
  安全自动重放，需要人工核对 plan/job/实际对象后处理。
- 普通 DAV 同 ID 换后端、同名新 ID、新授权、组变化和绑定缺失均不会发出 delete，
  也不会撤销替代 scope；旧中央 QA 未改。

## 6. 未覆盖事项与剩余风险

- 未在真实生产 Nextcloud/集群、真实签名/打包 app、真实 CA/代理、真实账号或真实
  Secret 上运行；隔离 Nextcloud 的 `app:enable` 使用仓库源码目录。
- app scope 记录仍以用户/host/port/root 为键，没有独立的 plan generation 字段；
  删除授权主要靠可信 mount 绑定和“没有剩余对该用户生效的 mount”。若新授权只先
  写入 scope、尚未创建 mount，再恰好发生旧授权清理，存在极窄的 allow/delete 竞争
  窗口；当前有绑定、精确 scope 和剩余 mount 检查，但没有在 scope 内编码代次。
- 绑定写失败后的清理是 best-effort；磁盘满、OCC 同时异常或 crash 的物理窗口仍需
  现场验证。创建/删除回执丢失的合成测试覆盖了正常回读路径，不等价于真实网络故障。
- `nextcloud_external.remove` 对旧双人无绑定状态也会 fail closed，需要显式
  adopt；只对 `exchange_revoke` 的旧双人无绑定路径保留兼容。旧单账号已完成且无
  mount 的状态无法自动建立绑定。
- 未覆盖真实生产证书轮换、OIDC、跨节点一致性、卷满、备份恢复、真实网络故障或
  生产账号停用；这些仍由统筹现场验收。

## 7. 回退方式

1. 代码回退：`git revert ecea1a39` 并回退本报告提交。回退只恢复代码，不会删除
   绑定、PVC、Documents、共享库或恢复旧授权；回退后不要让旧任务直接执行原
   remove。
2. 现场先停止旧任务并发起核对：确认实际 mount ID、用户、无组、backend、host/root
   和 `nextcloud-mount.json` 是否一致；不确定时不要 delete、不要 `lab_exchange_dav:revoke`。
3. 若需要移除，使用当前绑定的 `nextcloud_external.py remove` 或原
   `exchange_revoke.py`；保留 PVC、`files`、Documents、共享库和 Nextcloud 账号。
   scope 只应在无剩余同用户 scoped mount 时撤销。
4. 旧无绑定状态先按实际唯一 mount 核对后 `adopt`；不要通过删除规则来“修复”缺失
   记录。

## 8. 提交

- 代码：`ecea1a39`（`R50-13: bind Nextcloud mount removal to trusted identity`）。
- 报告提交：本文件所在提交。

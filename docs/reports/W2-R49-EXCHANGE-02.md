# W2 R49 第二轮 · 身份/组/人工撤权分离

源码提交：`db1b66e5`。起点 `77cdddcc`。只改 `deploy/coder-candidate/r49/identity` 与报告。

## 复跑

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence/deploy/coder-candidate/r49/identity
python3 -IB -m unittest discover -s tests -v
# Ran 12 tests ... OK

cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
git diff --check
# 无输出

bash /home/jay1an/coder/development/scripts/review/r49/combine.sh \
  Joint.test_handoff Joint.test_account_disabled Joint.test_uid
# Ran 3 tests ... OK
```

## 修改

- 绑定内部状态拆成三个独立标志：
  - `identity_active`（账号有效）
  - `group_present`（组成员）
  - `manual_revoked`（人工撤权）
  - `enabled = identity_active AND group_present AND NOT manual_revoked`
  - 任一事件都原子更新三标志/派生 enabled/generation，workspace enabled/generation 同步。
- `set_active(false)` 后再 `set_membership(true)` 不再恢复绑定；反向交错同样不会绕过；旧授权因 generation 变化继续失效。
- 显式恢复：
  - `set_active`/`set_membership` 只改各自标志；
  - `revoke` 只设置人工撤权；
  - `enable` 只清除人工撤权，不覆盖账号/组状态；
  - 新增 `restore(storage_id, attester)` 原子恢复 active + group + 清除人工撤权。
- 迁库：`Registry` 启动时检查旧 R49 SQLite 表，新增缺失的三个标志列；旧 `enabled=0` 记录映射为 `manual_revoked=1`，避免升级时意外恢复；旧 `enabled=1` 记录三标志为允许。新增 `test_old_sqlite_schema_is_migrated_safely`。
- 身份形状统一（与 W3 contract 对齐）：
  - POSIX UID 必须是非布尔整数 `1000..2147483646`；拒绝 99/999/0/越上界/True；
  - `coder_uuid` 必须符合标准小写 UUID 格式 `CODER_UUID_RE`，拒绝大写/非法；
  - `nc_uid` 使用 W3 `NC_UID_RE = ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`，拒绝空、斜杠、点开头等；
  - 最小契约校验同样执行这些规则。
- 保留：最小六字段导出、无路径/密钥、issuer+sub 与 Coder UUID/Nextcloud UID/POSIX UID/storage_id 唯一约束、可信 attester、显式 subject link、昵称/邮箱不参与身份、并发登记单一绑定、撤权计划和多工作区。

## 组合测试

`combine.sh` 使用中央临时组合树；本次运行的三项均通过：

- `Joint.test_handoff`：合成最小绑定导出、临时双向交换、跨用户隔离、手动撤权后旧会话拒绝；
- `Joint.test_account_disabled`：`set_active(false)` 后 `set_membership(true)` 仍保持 disabled；
- `Joint.test_uid`：注册 UID 99 被拒绝。

## 未验证/边界

- 只有临时 SQLite、合成身份、本机线程和中央临时组合树；未连真实 OIDC/Coder/Nextcloud、NAS、用户数据、集群、凭据或生产。
- 未验证真实 NAS UID 映射（现场仍为 99）、真实 NFS 导出/挂载执行、真实 W1/W3 适配器和其他 worker 本轮改动。
- 未做跨进程 SQLite 高并发压力和多工作区运行挂载/卸载；单元测试的并发是线程级。
- 未运行完整 R49 组合 10 项，仅按任务选择 `test_handoff/test_account_disabled/test_uid`。

## 回退

仅修改 `identity` 包内的 SQLite schema/logic 与测试，未改其他 worker 或现场。回退到 `77cdddcc` 时保留数据库文件；升级新增列可保留，旧版本可忽略，但不要删除绑定或撤权记录。生产启用前需由中央/W1/W3 使用真实可信 attester 和隔离挂载验收。

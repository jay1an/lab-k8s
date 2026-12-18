# W2 R49 第三轮 · 严格状态开关与恢复边界

源码提交：`2a78ca3e`。起点 `2eeab2f7`。只改 `deploy/coder-candidate/r49/identity/` 与本报告。

## 复跑

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence/deploy/coder-candidate/r49/identity
python3 -IB -m unittest discover -s tests -v
# Ran 14 tests ... OK

cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
git diff --check
# 无输出

cd /tmp
bash /home/jay1an/coder/development/scripts/review/r49/combine.sh \
  Joint.test_handoff Joint.test_invalid_status Joint.test_account_disabled Joint.test_lifecycle
# Ran 4 tests ... OK
```

## 修改

- `set_active` 与 `set_membership` 严格使用 `isinstance(value, bool)`：
  - 字符串 `"false"`/`"true"`、整数 `0`/`1`、`null`、空列表/对象等非布尔输入抛出 `InvalidEvidence`；
  - 失败发生在读取/写入事务前或锁内校验阶段，不改变 `enabled`、`generation`、workspace 权限，也不使旧授权重新有效；
  - 旧的 `bool(value)` 强转已移除。
- 注册证据 `BindingEvidence.active/group_present` 同样要求严格布尔；非布尔拒绝为无效证据，false 仍按未启用/离组拒绝。
- 保留三个独立状态（账号有效、组内、人工撤权）及组合 `enabled` 规则；普通 `set_active`/`set_membership` 只改对应标志，不调用全量恢复；`enable` 只清人工撤权。
- `restore` 明确授权边界：
  - `Registry(..., restore_attesters=[...])` 可配置独立的显式恢复授权者；
  - 未提供时默认沿用 `trusted_attesters` 保持第一、二轮接口兼容；
  - 生产应配置独立的 `restore_attesters`，普通同步 attester 不得调用全量恢复；
  - 测试中普通同步 attester 调用 `restore` 被拒绝，恢复 attester 才能原子恢复 active+group+清除人工撤权。
- 保留第二轮 SQLite 升级列逻辑、UID 1000..2147483646、标准小写 UUID、W3 `NC_UID_RE`、六字段契约、默认关闭和所有既有测试。

## 测试覆盖（14 项）

- 非布尔状态负测：对 `set_active`/`set_membership` 传字符串/整数/None/容器，断言状态、generation、workspaces、授权均保持；
- 注册 active/group_present 非布尔拒绝；
- 显式恢复授权者边界；
- 第二轮遗留：三开关独立、交错事件、SQLite 升级、UID/身份形状、命名不推断、subject 显式链路、并发登记、撤权重放、多工作区、最小契约。

## 未验证/边界

- 仅临时 SQLite、合成身份、本机线程和中央临时组合树；未接真实 OIDC/Coder/Nextcloud、NAS、用户数据、集群、凭据或生产。
- 未验证真实 NAS 导出 UID 映射与真实挂载撤销；现有 NAS UID 合并问题仍阻断上线，本包只输出绑定/撤权契约。
- 未做跨进程 SQLite 高并发压力及真实多工作区运行挂载/卸载。
- 本轮只运行任务指定 4 项组合测试；未重跑其他 worker 用例或完整 15 项组合。

## 回退

仅改 `identity` 包及测试，未改其他 worker。回退到 `2eeab2f7` 时保留 SQLite 文件；新增列/标志可被旧版本忽略，但不要删除绑定或撤权记录。生产启用前需中央配置受信 attester/恢复授权者并完成现场隔离挂载验收。

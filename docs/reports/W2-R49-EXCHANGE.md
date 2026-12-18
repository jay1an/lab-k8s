# W2 R49 · 账号绑定与撤权

源码提交：`a71a2a2c`。起点 `7bcd64ac`。仅新增：

- `deploy/coder-candidate/r49/identity/registry.py`
- `deploy/coder-candidate/r49/identity/__init__.py`
- `deploy/coder-candidate/r49/identity/README.md`
- `deploy/coder-candidate/r49/identity/tests/test_registry.py`

## 复跑

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence/deploy/coder-candidate/r49/identity
python3 -IB -m unittest discover -s tests -v
# Ran 9 tests ... OK
# exit 0

cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
git diff --check
# 无输出，exit 0
```

## 契约

登记/查询/导出以 OIDC issuer+subject 为不可变身份键，分别保存并唯一约束：

- `coder_uuid`（Coder 不可变 UUID，校验 UUID 格式并唯一）
- `nc_uid`（Nextcloud UID，唯一）
- `posix_uid`（POSIX UID，唯一正整数）
- `storage_id`（随机 32 位小写十六进制；可由服务生成，唯一）
- `enabled`
- `generation`（任何成员变化/停用/撤权/恢复递增）

导出给 W1/W3 的最小绑定严格仅含共享六字段：

```json
{
  "storage_id": "<32 lowercase hex>",
  "coder_uuid": "<Coder UUID>",
  "nc_uid": "<Nextcloud UID>",
  "posix_uid": 1001,
  "enabled": true,
  "generation": 1
}
```

`export_bindings` 不输出路径、密钥、令牌、姓名、登录名或邮箱；`validate_minimal_binding` 拒绝额外字段。`mount_revocation_plan` 输出已撤销绑定对应的 `storage_id/generation/workspaces` 和 `unmount` 动作，供 W1/W3 生成运行中工作区卸载计划，不含物理路径。

## 证据与身份规则

- 所有登记、变更、撤权必须来自 `trusted_attesters`；未知 attester 拒绝。
- 身份缺失（issuer、subject、coder_uuid、nc_uid、attester 缺失）、UUID/UID/storage_id 非法、未启用或不在要求的组内均拒绝。
- 唯一冲突（同一 issuer+subject 不同绑定、任意其他绑定复用 coder_uuid/nc_uid/posix_uid/storage_id/workspace_id）拒绝。
- 昵称、登录名、邮箱仅为展示字段，不参与查询或关联；同名/同邮箱但不同 issuer+subject 仍是不同身份。
- 两个客户端 subject：相同 canonical subject 可关联；不同字符串不能按用户名/邮箱直接推导，必须由可信 attester 记录显式 `SubjectLinkEvidence`，否则登记拒绝（`subject_link_required`）。
- 同一 evidence 的重复登记幂等；并发登记受 SQLite `BEGIN IMMEDIATE`、唯一约束和进程内写锁保护，只产生一条绑定（测试 8 线程并发）。
- 离组/停用通过 `set_membership`/`set_active` 立即禁用；`generation` 递增，所有 workspace 的授权和挂载计划同步失效。
- `revoke` 递增 generation、禁用绑定和所有工作区；`enable` 可显式恢复并继续递增 generation。
- `authorize` 同时校验绑定 enabled、generation、workspace 存在/启用/当前 generation；`validate_authorization` 重放旧授权在撤权/离组/停用后返回 false。
- 多工作区：同一绑定可登记多个 workspace；各自授权；撤权计划一次列出全部；重放全部失效。

## 测试覆盖

9 项 unittest：最小契约和导出无路径/密钥、缺失/不可信证据、字段冲突/同名同邮箱不推断、幂等/8 线程并发重复、客户端 subject 显式链路、离组/停用/撤权/恢复/generation 重放、多工作区隔离与卸载计划、拒绝输出格式、额外字段拒绝。

## 模拟边界与未验证项

- 仅合成证据、临时 SQLite 和本机线程；没有真实 OIDC/Coder/Nextcloud 适配器、真实账号、数据库、NAS、集群或凭据。
- 未验证真实 NAS 导出 UID 隔离；协调报告已实测当前 NAS 将 UID 映射为 99 且互相可读写，本契约只能输出绑定/撤权计划，不能证明存储端隔离。
- 未做多进程 SQLite 竞争压力、真实多工作区运行挂载卸载、外部 NFS/配额/备份恢复；真实集成需中央/W1 提供受信证据适配器和挂载执行器。
- 未实现 UI 或门户；不向客户端下发路径/密钥。

## 联调依赖

- W1 使用最小绑定和 revocation plan 生成/收回独立 NAS 挂载；要求在挂载前再次按当前 generation 校验，不能缓存旧授权。
- W3 提供 issuer+sub、Coder UUID、Nextcloud UID、POSIX UID、storage_id 的可信证据；需要真实环境时由运维/中央注入受信 attester，而不是由客户端提交昵称/邮箱。
- 生产部署需替换合成 registry SQLite 路径和 attester 列表，并接入真实隔离存储；本提交未修改任何现场或中央目录。

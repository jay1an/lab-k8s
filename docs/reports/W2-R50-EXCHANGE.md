# W2 R50 · 身份授权与 Policy 数据流

源码提交：`94fc11bf`。起点 `3ff4f1ab`。未修改 W1/W3/W4 工作树、中央或其他现场；仅改：

- `deploy/coder-candidate/r49/identity/`（第二轮已有的严格状态与恢复边界保持不变）
- `services/lab-policy/migrations/0032_exchange.sql`
- `services/lab-policy/internal/store/exchange.go`
- `services/lab-policy/internal/store/exchange_test.go`
- `services/lab-policy/internal/store/exchange_constraint_test.go`
- `services/lab-policy/internal/store/r50samples/*.json`
- `services/lab-policy/internal/store/runtime_ops.go`
- `services/lab-policy/internal/store/runtime.go`
- `services/lab-policy/internal/httpapi/exchange.go`
- `services/lab-policy/internal/httpapi/exchange_http_test.go`
- `services/lab-policy/internal/httpapi/api.go`
- `services/lab-policy/internal/httpapi/serve.go`

## 复跑命令与结果

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH
export GOPROXY=off GOTOOLCHAIN=local
git diff --check
(cd deploy/coder-candidate/r49/identity && python3 -IB -m unittest discover -s tests -v)
# Ran 14 tests ... OK
(cd services/lab-policy && \
  LAB_POLICY_TEST_DSN=postgres://labpolicy@127.0.0.1:55432/postgres \
  go test ./internal/store ./internal/httpapi -run 'Exchange|R50' -count=1)
# ok lab.internal/lab-policy/internal/store
# ok lab.internal/lab-policy/internal/httpapi
```

测试 PostgreSQL 为本机临时 `tmp-pg/r50-pg`（55432），未连接现场数据库。

## 新接口与样例

默认关闭：`LAB_POLICY_EXCHANGE_ENABLED` 必须严格为 `true` 才启用；未配置为 `false`。打开时不改变旧用户 desired/constraints，绑定来自显式管理导入。

Admin（现有 Coder 管理鉴权）：

- `GET /api/v2/lab/platform/admin/exchange`：最小六字段绑定列表（无姓名/邮箱/路径/密钥）
- `POST /api/v2/lab/platform/admin/exchange/bindings`：受控导入（`issuer`,`subject`,`storage_id`,`coder_uuid`,`nc_uid`,`posix_uid`,`active`,`group_present`,`expected_generation`，也兼容 `binding` 包装）
- `POST /api/v2/lab/platform/admin/exchange/{storage_id}/revoke`：人工撤权

服务端角色：

- `POST /internal/v1/storage/exchange/observations`（`storage` 角色，可信 W1 观察）→ 原子 `pending` → `ready`
- `POST /internal/v1/storage/exchange/status`（`exchange-sync` 角色）→ 仅同步账号/组状态
- `POST /internal/v1/storage/exchange/{storage_id}/restore`（独立 `exchange-restore` 角色）→ 显式恢复；普通同步角色拒绝

接口样例已放在：

- `services/lab-policy/internal/store/r50samples/r50_exchange_fixtures.json`（中央两人合成夹具副本）
- `services/lab-policy/internal/store/r50samples/r50_exchange_projection.json`（W3/W4 可消费的最小 desired exchange projection 样例）
- `services/lab-policy/internal/store/r50samples/r50_exchange_import.json`
- `services/lab-policy/internal/store/r50samples/r50_exchange_observation.json`

## 实现

- 新迁移 `0032_exchange.sql` 新增独立 `exchange_bindings` 表；六字段身份为 `storage_id/coder_uuid/nc_uid/posix_uid/enabled/generation`，内部保存 issuer+subject、认证标志、phase、PVC/volumeHandle、容量、revision；唯一约束覆盖 storage/coder/nc/uid/(issuer,subject)/claim/namespace。
- 导入核对现有 `homes`：要求 READY、POSIX UID/GID 与 home 登记一致、namespace 一致；拒绝缺少 home、UID 不匹配、跨用户复用、换卷、过时代次、非法状态和非布尔 JSON 值。
- 账号有效、组成员、人工撤权三开关独立；`enabled = active && group && !manual`。导入/状态变更只改各自标志；普通同步不调用 restore；撤权保留卷与记录。
- phase：新绑定 pending；可信 W1 observation 明确核对 storage/coder/namespace/claim/posix/capacity/generation，且只接受当前 pending、enabled，原子转 ready；ready 后不同 PVC/volume 拒绝，撤销后 observation 拒绝；恢复需要独立授权并回到 pending（清空 PVC 观察值，保留卷资源由 W3/W4 处理）。
- 每次绑定更新/observation/revoke/restore 递增 exchange revision 与 ledger revision，`DesiredState.Revision` 随之增加，触发 Runtime 刷新；旧用户无 exchange 时 JSON 省略该字段。
- `DesiredStateUser.Exchange` 与 `Constraints.Exchange` 使用同一可选 `ExchangeProjection`（storage_id, claim, posix_uid, capacity_bytes, generation, phase, pvc_uid, volume_handle）；不加入 `VolumeClaims`、home 或公共库白名单。
- `Decide` 在 allow 时附带 exchange constraints（pending/ready/revoked），供 W3 决定预留/挂载/卸载；未配置用户保持原 constraints。
- 默认关闭由 `httpapi.Server.ExchangeEnabled` 和 `LAB_POLICY_EXCHANGE_ENABLED` 控制；关闭时 admin/import/status/observation/restore 拒绝，旧协议不变。

## 未实测/边界

- 本轮仅用临时 PostgreSQL 与合成账号/卷观察；未连接真实集群、Longhorn、PVC/PV、NAS、W1 观察器、W3 Runtime 或 W4 Nextcloud 服务。
- W1 的真实 observation JSON 还需与统筹/W1 的最终字段对齐；本模块按 README/fixtures 的 `storage_id,coder_uuid,namespace,claim,posix_uid,capacity_bytes,generation,pvc_uid,volume_handle` 字段接收。
- 真实 `NamespaceReady`、home 登记、PVC UID/volumeHandle、双副本调度、备份、网络策略和撤权时旧挂载/会话实际解除不在本提交验证范围。
- `LAB_POLICY_EXCHANGE_ENABLED` 的主进程环境解析未做启动集成测试；默认零值 false 保持关闭。真实恢复 token 角色需部署配置。
- 未修改/提交其他 worker 文件，也未修改中央验收脚本。

## 回退与依赖

- 回退：移除/关闭 `LAB_POLICY_EXCHANGE_ENABLED`，保留 `exchange_bindings` 表与数据；不要删除已有 PVC。迁移为新增表，可保留，旧版本忽略；如需完全移除先确认无绑定/卷引用再另行审批。
- 依赖：W3 读取并实现 `DesiredStateUser.Exchange`/`Constraints.Exchange` 的 pending/ready/revoked 语义、每用户独立卷配额与撤销动作；W4 消费 same phase/claim/storage; W1 提供上述可信 observation，并独立处理卷备份/恢复；中央负责实际集群与现场账号联调。

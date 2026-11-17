# R14 Home resize：内部契约与部署/回退

## 迁移

`migrations/0006_home_resize.sql`（服务启动自动应用，additive）：

- `storage_tasks.operation`，缺省 `'provision'`，只允许 `provision|resize`；
- `storage_tasks.previous_quota_bytes`（resize 的已确认旧上限，可空，>0）；
- `storage_tasks.used_bytes`（report 的实际使用测量，可空，>=0）。

旧任务、旧 receipt、租约/attempt fencing 不变；旧行自动视为 `provision`。

## 对外（W4 复用 v1.1）

- 目标：`limits.home_bytes`（PATCH admin user，MiB 对齐；未建 Home 只保存目标）。
- 实际：`home.quota.hard_limit_bytes` 只由 READY report 写入；初建/调整中保持旧值，初建为 null。
- 调整中：`home.status=PROVISIONING`、`home.provision_task_id` 指向新任务；失败
  `home.status=FAILED` + `last_error`，保留最后确认值。
- 成功：`home.status=READY`、hard_limit 等于目标、`used_bytes` 如上报则更新。
- 同目标重复提交幂等；PENDING 可改目标，LEASED 改不同目标冲突；FAILED 同目标重试创建
  新任务代次，旧 receipt/任务保留。

## 内部 claim/report

claim 响应新增/默认：

```json
{"operation":"resize","previous_quota_bytes":34359738368,"quota_bytes":68719476736}
```

- 旧任务 `operation` 缺省为 `provision`，`previous_quota_bytes` 为空。
- report 可带 `used_bytes`（非负实测）；READY 仍要求 claim/volume/uid/gid/project/
  namespace_ready/home_ready/export 证据与 hard_limit 精确等于任务目标。
- resize READY 还要求任务 `previous_quota_bytes` 与 Home 当前确认 hard_limit 一致；
  旧任务结果不能覆盖新代次（`provision_task_id` 校验）。
- 失败不会修改 hard_limit；重试由新的 PENDING 任务真正可领取。

## 服务器检查

- 调整前锁 subject（与 admission 相同锁顺序），并检查 `reservations` 的
  `RESERVED|COMMITTED`；有使用/预留计算资源时拒绝，提示先停止工作区。
- 缩容目标低于 `homes.used_bytes` 拒绝；不删除文件。
- W1 仍须独立查 Pod/PVC；服务端检查不能替代现场检查。

## W3 desired-state

`DesiredState.users[].quota.home_storage_bytes` 已增加：

- 初建/未 READY：目标容量；
- 调整期间：至少 `max(目标, 旧实际绑定)`；
- READY 后：收敛为该账号实际 hard_limit；
- 无 Home/零目标：0，不会写死 100Gi。

## 部署

1. 部署新 Policy 镜像/二进制；启动时自动应用 0006。
2. 先验证 `/healthz`、旧任务 claim（operation=provision）、admin PATCH 同一目标幂等。
3. W3 消费新字段后，再执行真实 resize；W1 执行前查 Pod/PVC、执行后精确回读。
4. W4 不需要换客户端；`hard_limit_bytes` 未变语义（只表示已验证值）。

## 回退

- 二进制回退到旧版本可忽略新列；不要删除 0006 列，否则丢失任务代次/验收证据。
- 如必须回退 schema，先确认无 open resize 任务并备份，再：
  `ALTER TABLE storage_tasks DROP CONSTRAINT ...; DROP COLUMN ...`（不推荐，历史不可恢复）。
- 回退 W3：旧 W3 会忽略 `home_storage_bytes` 额外字段；不要回退到写死 100Gi 的版本。
- 失败任务保留数据与旧任务记录，可重新 PATCH 同目标生成新任务。

## 证据

`synthetic PG`（本机 55432 的随机 schema）集成测试，无真实库/集群写。

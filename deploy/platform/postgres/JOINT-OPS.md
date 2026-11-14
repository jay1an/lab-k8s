# 联合验收：PostgreSQL 持久化与恢复（不执行）

现网仍是 `lab-coder-pilot` 的 emptyDir；`lab-portal` 已有 `local-platform` PV/PVC。
**保留旧 Coder Pod、其 emptyDir、`lab-portal` 全部 PV/PVC 与目录**，不靠删除旧 Pod
备份自身，也不把现网降级到 PG16。生产候选固定 `postgres:18.6@sha256:e3d24f69…ddf3c42`；
本机 PG16 只服务单测。

## 独立实例

- 新 namespace `lab-platform`，独立 StatefulSet/Service；独立角色 `coder` 与独立
  `coder` 库（Lab Policy 可用同一实例的另一库/角色，不复用 Coder 表）。
- 数据/备份 PV 均为 Retain，节点亲和 `lab-control-01`，目录
  `/data/lab-platform/{postgres,postgres-backups}`（999:999 0700）。
- Secret 新生成，不与 pilot 共用；Secret 只是 base64，不是加密。

## 备份与恢复

1. 从现网 pod 取 `pg_dump --format=custom --no-owner --no-acl`，记录 SHA-256。
2. 在候选库 `pg_restore` 到独立数据库，`db-verify.py --execute` 比对
   users/workspaces/workspace_builds/templates/template_versions/files 行数。
3. 不只比行数：必须比对不可变 ID 及关联（users/workspaces/templates/template_versions/
   workspace_builds/files），关键状态与密码哈希摘要；行数相同但 ID、template/build
   关联或哈希不同即失败，停止切换。仅输出数量/差异定位/摘要，不输出凭据或真实行。
4. 停止条件：上述任一差异、恢复错误或校验超时；保留旧库/emptyDir 与候选卷，
   只按保存的旧 Secret 与 Deployment 恢复入口，不删除 Namespace/PVC。
5. 回滚：Coder 恢复原 `CODER_PG_CONNECTION_URL` Secret，启动旧库；候选库/PV 保留。

## 验收证据

Pod UID 变化后数据仍在；`psql` 可登录；行数一致；备份 SHA 与恢复日志；旧 Pod 未被删除。

只做合成库演练（PG16）可，但不得据此宣称现网恢复通过。真实备份、Secret 创建、
目录准备与切换列为联合步骤。

# R30 验收：暂不发布，原三位 worker 修跨组件接线

2026-12-01，新加坡时间。W1 47087bb、W2 ca82f15/af1012c、W4 93fe624/9f01d94
报告与源码已读；产品尚未合入或部署。现网保持 R29。

## 已通过与新增复现

- W1 原 6 项、W4 原 3 文件 7 项目标测试中央复测通过。
- W2 原 TestR30NFSHomeObservationAndLocation 在中央自有随机 PostgreSQL 通过，无 skip。
- W1 新 4 项：真实 NFS 零值正例过，其余 3 项失败：
  真实 Longhorn CR 结构解析、缺 used 仍 fresh、producer 缺 W2 必需字段。
- W2 新 2 个顶层目标失败：缺失/null 的 used_bytes 被 HTTP 200 接受并写成 0；
  含合法 location + 错 project usage 的请求返回 409，但 location 已改变。
- W4 新 2 项失败：按真实 W2 quota 嵌套结构，项目配额来源和过期采样时间均无法显示。
  同批原 3 项仍过，说明不是原页面整体损坏。
- 新测试均合成数据；随机 PG 库及进程、临时 UI 测试文件已回收。无真实库/个人文件写入。

## 需要修复

### W1：真实 CR 链及可执行 producer

现场只读验证的 Volume.status 没有 replicas 数组。实际副本是独立 replicas.longhorn.io
对象，节点/磁盘位于 Replica.spec；Node.status.diskStatus 以磁盘登记名为 key，包含 diskUUID、
diskPath，没有 status.diskStatus[diskID].disk.path。还应使用 PV.spec.csi.volumeHandle 找卷，
不能假定 PV 名和 Longhorn 卷名相同，并核对完整 PVC/PV/owner 绑定。

producer_document 当前给 volume/measurement，W2 接收 volume_name/backend_kind/usage，
也缺项目编号和正确 source 转换；没有周期采样/发送入口。缺 quota.bytesUsed 时仍标 fresh。
RBAC 需增加真实 replicas 只读资源。不能把合成单测结构当现场兼容证明。

### W2：缺失数值与拒绝后的写入

UsedBytes int64 无法区分缺失/null/0，须显式存在性校验。location 在 usage 校验前已提交，
须先完整校验再原子写入，任一错误不改变任何观测。source、时间及未知 disk_path 语义须与
producer 一致。location 与 usage 保持各自原时间和单调更新。

### W4：正式响应字段与数据来源选择

W2 字段实际为 home.quota.usage_observed_at/usage_source/usage_status；W4 错读 Home 顶层。
disk_usage unavailable 时其 source=coder_agent 还遮住有效 quota 来源。显示数值/时间/source/
stale 必须来自同一份有效观测。不要把旧 NFS 文件备份说成整卷快照。

## 复现入口

```bash
python3 scripts/review/r30-observer-probes.py --source /home/jay1an/coder/worktrees/w1-platform-storage
python3 scripts/review/r30-run-policy.py --source /home/jay1an/coder/worktrees/w2-round6-auth-evidence
```

UI 新测试源 `scripts/review/r30-portal-boundaries.test.tsx`，临时复制到 W4 的 src/tests/ 后
运行 Vitest 并删除自己新增的临时文件；保留三个既有未跟踪测试。
证据 target/review-r30/{observer-boundaries,policy-boundaries,portal-boundaries}.log。
现场 CR 字段证据 real-longhorn-shape.json，仅只读节点/卷元数据，无 Secret。

原 W1/W2/W4 按 R30F 提示词可同步修；最终 producer→API→UI 联调依次验收。
W3/W5 无新任务；不新 worker/自动消息，不构建或导入失败版本，不迁移/扩容/启停工作区。

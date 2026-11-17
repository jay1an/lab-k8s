# 原 W1：实现已建 Home 配额调整

沿用原树/分支，合入 `coordination-round14-start-v1`，先读 `contracts/R14-HOME-QUOTA.md`。R13G 安装器/自包含入口已通过，不重新打包全平台。现在用户明确要求改前端容量后实际生效，进入新功能。

你负责 `services/lab-storage/`、`scripts/storage/`、`deploy/storage/`：

- 实现 operation=resize（缺省仍 provision），与 W2 对齐 previous_quota_bytes/目标 quota_bytes。保留 UUID/UID/GID/project/目录/逻辑claim，不再一概拒绝已有Home容量变化。
- 检查真实已用量、无使用该PVC的Pod、绑定归属；缩容低于已用或挂载未停时结构化拒绝，不删除文件、不去掉硬限额。
- 静态NFS空StorageClass不能当成可随意在线扩缩PVC。交可执行的受控维护重绑流程，Retain保数据、同身份、有界等待和逐阶段幂等重试；不能只改磁盘quota后假报Kube容量同步。补必要的最小RBAC计划，不给通配权限。
- 初建/调整都回读硬限额、实际used bytes、NFS/Bound卷；失败不能假READY，保留阶段供续跑。恢复时读取实际后端，不能把目标写进注册表就当已执行。
- 安装入口仍可在临时dest真实运行；runner能消费新/旧任务与正确flat report，保留lease/outbox/去重。

用现有FakeBackend/Kube加必要的执行路径测试验证状态机、保留文件和身份、拒绝及部分失败恢复；临时包入口实测。真实ext4/NFS/root/集群维护由联合窗口做，worker不sudo、不访问真实队列/Secret/库，不碰既有/data目录。

交 `docs/reports/W1-R14.md` 和给统筹的具体root安装/维护入口。与W2按共同契约并行，缺真实值仅保留引用，不再重写runner/做整包SHA。未来商业NAS适配不在本轮。

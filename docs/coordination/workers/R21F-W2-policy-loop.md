# 原W2：先修Home producer，再补备份执行契约

现在并行开始，沿用`/home/jay1an/coder/worktrees/w2-round6-auth-evidence`；只改`services/lab-policy/`、`contracts/r21/`及自己的报告。读中央`docs/coordination/workers/ROUND21F-OFFLINE.md`和`docs/reports/W5-R21.md`。

先交小提交及`contracts/r21/HANDOFF-R21F.md`供W3/W4消费：

1. 修`store/runtime_ops.go`真实desired-state：申请/批准后Home尚未Ready即有backend_kind、storage_class、csi_driver、requested_bytes、namespace/claim和必要任务关联；容量目标真实可用于PVC，不能等READY报告才标识Longhorn。`quota.home_storage_bytes`与批准目标一致，不能因旧budget大于本次目标而创建更大PVC。实际容量/used仍保持观察值，不能写目标冒充生效。
2. 明确已有稳定UID/GID/短用户名如何在初始化前取得；既有身份复用，首次身份须受控、持久、唯一，普通用户不能自报，缺少身份不能假Ready。交清晰执行器契约，不让W3随手选10001或根据用户名哈希分配。
3. storage task领取增加后端隔离；兼容旧NAS执行器时未指定后端不能抢Longhorn任务，Longhorn执行器也不消费旧NAS任务。保现有lease/attempt/owner fencing，内部角色和凭据引用明确，门户不获内部写权限。

随后完成Home备份API：已有`/api/v2/lab/platform/me/home/backup-settings`及POST`/me/home/backups`，补本人active/latest任务读取（独立GET或并入settings）；提供target未配置/不可用状态。精确给DTO/状态/错误/CSRF例子，修掉旧handoff继续要求SSD sync的过时说明。

为W3提供实际手动任务领取/执行中/成功失败回报与设置desired通道，任务按owner+Home卷代次关联，重复请求/重启不产生重复备份，错owner/过期执行结果拒绝；失败/排队不能更新last_success。自动频率由W3映射Longhorn标准RecurringJob，不另写文件同步或第二套定时器。

目标测试用随机PG+真实HTTP：新申请到真实desired（不手补字段）；新旧执行器互不抢任务；本人读任务/错人拒绝；提交幂等/失败不改成功时间/扩容目标与实际分离。先小契约后完整功能；不把所有测试都靠手发READY当闭环，不重跑旧全矩阵。无真实DB/Secret/集群/下载；报告`docs/reports/W2-R21F.md`。

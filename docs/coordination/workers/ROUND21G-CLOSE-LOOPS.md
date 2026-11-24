# R21G：修真实producer/consumer闭环

先读中央`docs/reports/COORDINATOR-R21G-REVIEW.md`和`contracts/R21-LONGHORN-HOME.md`；沿用原工作树、目录所有权及R21F边界。三节点Ready/调度恢复不代表Longhorn已部署；worker仍无sudo/SSH/真实集群/真实Secret/用户文件权限。

**W1–W4现在可同时发送**：W1补实际下载及CRD依据；W2优先提交可执行接口小ref；W3先独立实现初始化，随后接W2；W4已可直接按W2真实DTO修，不再等不存在的handoff。W5等W2/W3真实组合可运行后发送，不等镜像下载完成。

已有handoff就在共享磁盘的绝对路径，不能只检查自己checkout然后宣布未到：

- W2：`/home/jay1an/coder/worktrees/w2-round6-auth-evidence/contracts/r21/HANDOFF-R21F.md`；本轮补`HANDOFF-R21G.md`，注明实际小ref。
- W1：`/home/jay1an/coder/worktrees/w1-platform-storage/deploy/longhorn-pilot/HANDOFF-R21.md`；实际chart也已缓存。

固定已存在的公共backup DTO为`active`、`latest`、`items`、`backup_id`；W4消费或显式转换，别让自建fixture把字段改成active_task/task_id。W3拥有实际初始化执行/观察producer，W2保存与校验结果；不得要求Policy先凭空initialized=true。备份claim由W2实现既定路径，自动调度用Longhorn标准RecurringJob。

只修列出的断点及必要相邻字段，不重做已过CPU/GPU/认证矩阵，不建额外SHA/旧回退包。仅W1按原授权下载：缓存→可信大陆镜像→官方直连→必要时10.0.0.180:7890，总≤5MB/s/现有中央锁单队列。完成短报`docs/reports/W<n>-R21G.md`。

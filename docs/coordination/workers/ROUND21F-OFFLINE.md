# R21F：计算节点离线期间继续开发

**环境更新（2026-11-24 20:19 SGT）：两台compute均已恢复Ready，旧地址不变，仍SchedulingDisabled（之前cordon保留）。原任务与发送顺序不变，无需重发整份提示词；worker仍仅做本机开发测试，不自行解除调度/安装Longhorn/现场写。节点恢复不代表新后端已部署，实际试点等功能修复、镜像及主机前置齐备后由统筹推进。**

先读中央`docs/reports/COORDINATOR-R21F-STATUS.md`、`contracts/R21-LONGHORN-HOME.md`和对应提示词。沿用原worker/工作树，不新开任务，不自动跨线程发消息。

| Worker | 何时发送 | 工作及依赖 |
| --- | --- | --- |
| W1 | 现在 | 补真实镜像清单、下载缓存、官方chart/CRD与离线部署配置；先交字段小handoff，不等全量下载 |
| W2 | 现在 | 修Pending desired-state、分后端任务、身份来源、Home backup读取/执行契约；先交小提交给W3/W4 |
| W3 | 现在 | 先做实际任务执行/观察循环；最终接线等W2小契约及W1精确CRD字段，不等全量镜像 |
| W4 | 现在 | 先补备份交互测试；真实Home backup API接线等W2小契约 |
| W5 | 首条链路可运行后 | 增量验证真实API→Controller→受控Kube替身→报告→Portal；不等计算节点/全量镜像 |

W1–W4可以同时发。W2接口handoff固定`/home/jay1an/coder/worktrees/w2-round6-auth-evidence/contracts/r21/HANDOFF-R21F.md`；W1更新自身`deploy/longhorn-pilot/HANDOFF-R21.md`。先小提交，后完整功能，不以一句“待对方完成”停止独立工作。

共同分工：Policy负责批准目标、稳定身份/任务状态与读取接口；Runtime负责Home任务/PVC及Longhorn手动任务执行、真实观察回报，并把自动设置映射到标准RecurringJob。自动调度复用Longhorn，不再另造一套文件同步/cron后台。契约若需调整由W2写清具体字段、路由、角色、租约和样例，再由W3/W4消费。

首个验收里程碑是“申请→真实desired-state→Namespace/PVC→观察→Home Ready”，然后补“门户手动备份→标准Longhorn任务→状态→成功时间”。不得靠测试直接改库/手发READY跳过中间缺失产品代码。

所有worker不sudo/SSH/真实集群写/真实Secret/个人文件；测试使用临时数据和替身。只有W1下载，缓存→可信大陆镜像→官方直连→必要时10.0.0.180:7890，总≤5MB/s、中央锁单队列。无额外SHA、树比对、旧回退包或旧全矩阵。报告各写`docs/reports/W<n>-R21F.md`。

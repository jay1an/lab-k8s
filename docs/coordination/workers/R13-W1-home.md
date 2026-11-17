# 原W1：接通Home任务，准备最小实际执行

沿用原树/分支，安全合入 `coordination-round13-start-v1`，不新worker。读 `docs/coordination/REVIEW-R13.md` 和脱敏快照。四卡硬件采集已上线，不重做采集/发布包/整包SHA；本轮优先Home，逐卡Pod映射不混进来。

现场事实：r8-admin已有100GiB Home任务，PROVISIONING/无错误，但没有存储执行器及任务桥接运行。r8-member预算也是100GiB，Home尚未提交。真实UUID和任务ID见脱敏快照。保留用户额度与该任务，不删库/重建身份/重放零额度seed，不标假READY。

- 盘点并复用 `services/lab-storage`、现有quota-helper、内部tasks claim/report协议和R10/R11产物。补齐从Policy可信任务到窄权限executor再回报的可执行桥接/运行配置，避免另写一套存储系统。
- 核对当前冻结契约的 `coder-u-<完整UUID>` namespace、owner label、home claim、UID/GID/project分配一致；旧README中的u-uuid32示例不能直接套。Namespace由W3准备，缺少/不归属时明确失败，不能代建或接管别人的卷。
- 当前临时NFS在lab-control-01，未来NAS是集群外设备；不要求NAS加入K8s。准备独立候选Home根、旧registry/现存UID/project冲突检查、硬块/硬inode额度验证、NFS导出与Retain PV/PVC步骤，保留旧数据。缺实际磁盘/身份输入时交只读预检，不猜路径/ID。
- 任务必须幂等并可重试；只有真实目录/权限/硬配额及正确归属PV/PVC Bound都验证后回READY；失败回明确错误，不能永远只有PROVISIONING。相同任务保留同一持久身份。
- root、宿主存储/NFS、真实库/集群写全部留用户/统筹联合验收。交实际可运行入口、必要参数/Secret引用、精确范围和保数据停止/回退；不要只有概念说明。Token不给前端/工作区，worker不读live私有凭据。

本机用自有合成任务验证claim→执行→report、失败和幂等；明确模拟与真实quota验证的边界。输出给W3的Home/namespace前置条件，短报告 `docs/reports/W1-R13.md`。不在当前Home队列上操作，不sudo，不新建真实卷，不重跑旧全套矩阵。

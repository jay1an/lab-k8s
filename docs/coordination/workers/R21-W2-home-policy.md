# 原 W2：Longhorn Home 权限、容量与备份接口

现在开始，与W1/W3/W4并行。沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`，改 `services/lab-policy/`、你拥有的 `contracts/r21/` 与报告。先读中央 `/home/jay1an/coder/development/contracts/R21-LONGHORN-HOME.md`。

**先交小契约，不等整个后端完成**：现有Home/管理员配置/申请审批/备份端点的增量字段、READY/PENDING/扩容中/失败样例、受信内部观察输入，写 `contracts/r21/HANDOFF.md` 与JSON fixtures，供W3/W4立即消费。精确字段由你统一，不让消费者各造一套。

实现：

- `longhorn` Home后端，每owner一份namespace/claim/UID/GID/短用户名；Longhorn不要求旧project-id/目录NFS导出证明。保不可变UUID和本人授权，不能信用户自报PVC/UID；成员/管理员职责维持。
- Namespace先Ready再创建/初始化PVC，再根据可信实际Bound/CSI/容量/权限观察置HomeReady。重试幂等、过期/错owner回报拒绝，避免“没Home不能建namespace、没namespace不能有Home”的循环。
- 用户容量配置/审批和实际容量分开，扩容观测完成再成功，不支持缩容。只记一份个人Home，不重复扣Home+SSD；未知用量返回null，不把Longhorn含快照物理用量当文件已用量。
- 复用现有备份/立即执行/自动开关语义，改接W3的Longhorn结果；保last-success仅在真实完成时更新，失败不抹掉，任务幂等。W1给版本字段前先定义独立观察DTO。NAS是control `/data`，路径由后台配置而非用户任意输入。
- 旧实验数据不要求回退，不做全量迁移/回退包；可简化旧分支，但不删真实库/账号，不大改CPU/GPU账本。新后端不静默回落NAS或空Home。

用临时库/真实HTTP做本次申请→待配置→观察Ready、错owner拒绝、扩容观察、备份成败时间等目标测试，外加一条CPU兼容回归。复用现有Go/依赖，不下载新SDK，不重跑R6认证矩阵/整树SHA。无root/SSH/集群或真实库/Secret访问。小契约尽快交；最终 `docs/reports/W2-R21.md` 简短列提交/测试/给W3/W4的输入。

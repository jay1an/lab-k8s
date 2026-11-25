# 原W1：新NAS独立备份恢复材料

现在开始，与W2/W3并行。沿用 `/home/jay1an/coder/worktrees/w1-platform-storage` 原分支，不新worker/worktree。只改 `deploy/platform/nas-pilot/` 新目录及自己的报告；中央其它目录只读参考，不整库merge覆盖。先读中央绝对路径 `/home/jay1an/coder/development/contracts/R22-NAS-HOME-PILOT.md` 和 `deploy/platform/network-current.json`，本提示词不假定你有上下文。

NAS是192.168.1.201、网页管理、nas卷30000000MB，NFSv4 `/nas`，五目录99:99；基础IO已过、临时挂载已卸载，不重复挂载测试或猜测UID映射。旧default目标control .205仍保留，新拟nas-main。只交准备材料，不实际sudo/SSH/kubectl/挂载/写NAS/读取Secret，不下载。

1. 先交小handoff `deploy/platform/nas-pilot/HANDOFF-R22.json`：Longhorn1.13新target对象、准确NFS URL/4.1选项、test StorageClass及volume目标关系、受影响资源清单。中央已读CRD：Volume.spec.backupTargetName存在，Backup.spec无此字段；SC支持parameters.backupTargetName。不要仅改Policy URL或替换default。
2. 提供**全新**1Gi RWX试验卷→少量非零标记/fsync→nas-main Completed备份→修改原标记→恢复为独立卷→校对时点文件的最短操作器/清单；复用已有CPU镜像、compute盘约束与Retain，默认不执行。备份状态URL必须真实属于新NAS目标与试验卷，不手编成功。保留原rwx-test/rwx-restored、旧备份/真实Home，不重跑写满扩容或批量清理。备份/恢复完成才算通过，target available不等于备份通过。
3. 给两compute执行的有限UID映射检查步骤：只在专用新测试目录，用两个不同普通UID/GID验证读写/权限；root写入变99:99不能代表all_squash或普通UID保留。结果不合格时明确归档/公共数据尚不可开放；不要在NAS索Shell、改网页规则或递归chown既有五目录，临时*(rw)按用户决定保留。
4. NAS试验通过后，给正式lab-home-longhorn class接nas-main的准确操作与保留检查。现有class参数不可直接patch；已有PVC/PV不删、现有卷不自动改target，Runtime volumes权限保持只读。保留旧default供历史恢复。只准备步骤，不由你执行重建class或切正式目标。
5. 交 `docs/reports/W1-R22.md`、准确小ref、未执行项/影响与针对性本机校验。无SHA清单、新镜像包/旧全矩阵/平台备份CronJob。若NAS或CRD细节缺证据，列精确缺项给统筹，不停在泛泛架构建议。

小handoff先交用户转给W3，最终包由原W5在三方齐后验。真实现场由统筹和用户统一做。

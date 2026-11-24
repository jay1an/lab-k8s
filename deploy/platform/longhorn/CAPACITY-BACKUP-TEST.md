# R21R：容量、扩容及NAS恢复测试（已执行通过）

2026-11-25用户明确回复“是”批准本范围，实际写满拒绝、1→2GiB在线扩容、真实NAS备份与独立2GiB恢复均已通过。三个测试Pod已删，两2GiB PVC及本次备份保留。结果见docs/reports/COORDINATOR-R21R-CAPACITY-RESTORE.md与target/prepare-longhorn-r21r-capacity-backup/result.json。以下是本次准确步骤的历史记录，不要盲目重跑填充或重新申请旧1GiB。

复用已验收的lab-longhorn-rwx-test/rwx-test，PVC UID必须仍为8bbefab3-e54c-4d43-ba1a-829e03c1e66c。仅操作本试验资源，不改变真实Home、用户额度、Policy/Runtime/Portal、账号、数据库或网关。本次范围为试验卷从1GiB增至2GiB，以及备份恢复成独立2GiB卷；完成后保留两卷合计4GiB逻辑容量与本次备份。用户已确认此范围，统筹执行完成，无主机sudo、下载、新worker或额外SHA流程。

## 准确步骤与通过条件

1. 仅从已批准rwx-smoke.yaml提取两个Pod创建，不能重新apply包含1GiB旧PVC请求的整份清单。继续非root UID/GID 31001、固定镜像Never拉取、compute节点、原NetworkPolicy。
2. 在/home/lh-test专用新文件.capacity-fill写入普通数据直到ENOSPC/EDQUOT，并fsync确认实际拒绝；设置不超过原卷文件系统总量的写入上限。必须核对挂载实际总量约1GiB且仍是试验PVC；不用稀疏文件、fallocate或宿主dd冒充写满。另一个Pod读旧文件正常，额外写入明确被容量限制拒绝。其它I/O错误不算通过。
3. 仅patch此PVC的spec.resources.requests.storage为2Gi，通过CSI扩容；不手改PV/Longhorn卷容量、不操作分区、不缩容。等PVC/PV、Longhorn容量和两个Pod的实际statvfs都增长；同一填充文件追加至少16MiB成功并fsync，三旧文件保持。若线上扩容未完成，保留现场并检查，不用宿主resize2fs绕过。
4. 删除仅本次创建的填充/拒绝测试文件，保留三旧文件；写入并fsync备份前标记。创建r21r-rwx-snapshot（spec.volume为原CSI handle、createSnapshot=true），等readyToUse/creationTime。再创建r21r-rwx-backup（snapshotName对应、backupMode=incremental），等status.state=Completed、progress=100、url/volumeSize/backupCreatedAt真实产生且无error。
5. 备份URL必须来自Completed Backup status且属于本次卷/临时NAS；不手编URL或把BackupTarget可访问当备份成功。备份后修改原卷标记并写入另一个仅备份后存在的文件。
6. 新建专用StorageClass lab-longhorn-rwx-test-restore，复制现有class已核对的参数，唯一新增fromBackup为实际URL；Retain、单副本、compute share-manager约束不变。创建rwx-restored 2GiB RWX PVC及rwx-restore-check非root Pod（同一试验namespace、t4-02），不覆盖原卷。
7. 恢复卷必须有不同PVC UID/PV/CSI handle；实际读到三旧文件及备份前标记，备份后文件不存在；原卷仍保留备份后版本。读取真实恢复状态、replica落点，不能只看PVC Bound。
8. 删除本次三个测试Pod释放计算资源，保留两PVC/PV、专用恢复class、快照和备份供后续验收。只删除已明确属于本次的临时填充文件，不泛删namespace/卷/备份或导出目录。

## 执行前准备（历史）与边界

执行前原卷为1GiB、Bound且已detached，无测试Pod。Longhorn CRD实际Snapshot/Backup字段已读，官方1.13支持RWX在线扩容和StorageClass fromBackup。Pod与2GiB patch的服务端dry-run先通过，随后用户确认并完成实际验证；preflight.json已更新执行状态，result.json记录实测结果，不把最初预检当通过证据。

本轮不验证应用一致性数据库备份、自动计划/门户上次成功时间、平台跨用户授权或真实用户Home切换；这些留后续接线测试。任何错误保存状态并停止，不放宽准入/网络、不进特权Pod绕过宿主权限。

官方依据：

- https://longhorn.io/docs/1.13.0/nodes-and-volumes/volumes/expansion/
- https://longhorn.io/docs/1.13.0/references/storage-class-parameters/
- https://longhorn.io/docs/1.13.0/snapshots-and-backups/backup-and-restore/restore-from-a-backup/

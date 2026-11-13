# 管理节点 ext4 项目配额维护

控制节点数据盘已在 2026-11-11 完成 ext4 项目配额转换。实际启用了 `project`、`quota` 和 `prjquota`，并读回内核配额计量及强制执行状态。以下是维护和验收流程。

## 已验证的转换

在管理节点用 e2fsprogs 1.47.0 创建带有样本文件的 64 MiB ext4 普通镜像文件。初始特性与现场数据盘的持久特性一致。在这个未挂载镜像上，`tune2fs -O project -Q prjquota` 成功新增 `project`、`quota` 和项目配额 inode，原 UUID 与样本文件 SHA-256 保持一致，转换前后 `e2fsck -fn` 均返回 0。该步骤只添加项目配额 inode。临时镜像已清理。实际部署后复验挂载和内核 enforcement，并在 NFS 试点上验证写入越限。[e2fsprogs tune2fs 说明](https://raw.githubusercontent.com/tytso/e2fsprogs/v1.47.0/misc/tune2fs.8.in)

## 维护窗口

1. **备份并核对设备。**把数据盘上的需保留数据复制到独立备份位置，核对校验和并抽样恢复。记录挂载点、设备、文件系统 UUID 和原 fstab 条目。核对该盘承载的数据库备份和其他持久数据已复制到独立位置并通过恢复抽查。
2. **停写并释放挂载。**记录使用该卷的备份 CronJob 的 suspend 原值，暂停新备份，等在途 Job 和备份读取 Pod 完成并释放挂载。管理员检查实际打开文件、绑定挂载及其他使用者。正常卸载成功后，重新确认设备身份和已卸载状态。
3. **离线检查和转换。**在确认的未挂载设备上先运行 `e2fsck -fn "$LAB_STORAGE_DEVICE"`，检查通过后使用 `tune2fs -O project -Q prjquota "$LAB_STORAGE_DEVICE"`。再运行 `e2fsck -fn`，用 `tune2fs -l` 核对 UUID、特性和项目配额 inode。遇到非零检查结果，先保留现场并查明原因。离线检查的耗时以实际数据盘为准。[e2fsck 使用说明](https://raw.githubusercontent.com/tytso/e2fsprogs/v1.47.0/e2fsck/e2fsck.8.in)
4. **恢复原路径并读回。**保留原 fstab 设备身份和其他挂载设置，增加 `prjquota` 后挂载回原路径。核对实际 UUID、挂载选项、关键文件校验和及配额 helper 的 accounting/enforcement。确认正确数据盘挂载并核对备份卷后，恢复原定时备份状态，执行一次备份和恢复核验。

回退保留原 fstab 记录。若配额验收失败，先维持用户存储关闭，检查文件系统完整性后决定是否使用原挂载配置恢复原消费者。挂载配置回退只改变挂载选项。磁盘元数据故障按验证过的独立备份恢复。

已授权的维护可使用 `scripts/storage/offline-ext4-repair.py` 与匹配现场的审阅计划、校验过的 amd64 quota helper。默认模式复核设备、fstab、备份容量和 CronJob 身份。管理员 `--execute` 模式暂停备份并核对占用，将只读数据挂载完整复制到系统 NVMe 的私有备份目录，逐文件验证内容与元数据并抽样恢复密文，然后才卸载与转换。复挂后重新比对数据并读回硬配额状态，再原子更新 fstab、恢复备份调度。卸载前失败时恢复原挂载和备份调度。卸载后失败时保留独立备份、进度和原 fstab 供排查，备份任务保持暂停。

计算节点名单确定后再配置 NFS 白名单、CSI 和试点用户卷。其前提仍包括真实越限、跨用户隔离、公共只读及重建保留验收。[NFS 静态卷试点接入](NFS-PILOT-ACTIVATION.md)

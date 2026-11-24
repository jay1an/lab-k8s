# R21R：容量、在线扩容及NAS恢复实测通过

2026-11-25 00:38 SGT。用户明确回复“是”，批准原试验卷1→2GiB及独立2GiB恢复卷范围，统筹已实际执行。无新worker、下载、主机sudo或真实Home/账号/数据库/网关修改。

- **容量硬限制**：UID/GID 31001通过普通写入填满1GiB试验卷，实际ENOSPC（errno 28）、可用字节0；另一节点额外写入也被拒绝，三旧文件仍可读。不是稀疏文件或界面模拟。
- **在线扩容**：仅patch原PVC到2GiB；同一PVC/PV、Longhorn容量及两客户端statvfs增长。文件系统总字节从1,021,313,024增至2,077,229,056，原填充文件成功追加16MiB并fsync，旧文件完整。未手改PV/分区或从宿主resize。
- **真实NAS备份**：清除本轮填充文件并fsync备份前标记；r21r-rwx-snapshot Ready后，r21r-rwx-backup实际Completed/100%，完成时间00:34:53 SGT，目标为control /data/lab-longhorn-backup。
- **独立恢复**：仅以Completed Backup返回的真实URL创建专用fromBackup class及新2GiB RWX卷，restoreRequired=false/healthy；非root容器实际读回三旧文件与备份前标记，备份后文件不存在。原卷仍保留备份后版本，证明恢复来自备份时点且未覆盖原盘。
- **落点与清理**：两卷唯一副本均在t4-01 /data/longhorn；control/系统盘不放副本。三个测试Pod已删，两PVC均Bound/2GiB/Retain且无Pod ownerReference，保留本次快照/备份及恢复class。旧CPU工作区仍Ready。

保留资源（namespace lab-longhorn-rwx-test，总逻辑4GiB）：

| PVC | PV/Longhorn Volume |
| --- | --- |
| rwx-test | pvc-8bbefab3-e54c-4d43-ba1a-829e03c1e66c |
| rwx-restored | pvc-b84034b7-60c8-4850-9f01-3735c02640f2 |

恢复class：lab-longhorn-rwx-test-restore；快照r21r-rwx-snapshot；备份r21r-rwx-backup。证据：target/prepare-longhorn-r21r-capacity-backup/result.json、capacity-*.json、backup-completed.json、restore-observation.json、restore-file-proof.json、original-file-proof-after-restore.json及final-replica-placement.json。state=passed，不是dry-run。

限制：填充用零数据，压缩/去重后的备份大小不能代表真实模型/数据集的体积或吞吐；本轮不作性能结论。不验证应用一致性数据库备份、自动计划/门户最后成功时间、平台跨用户授权、真实Home接线、Coder/IDE/GPU。后续应发布并接线已验收的控制服务/门户候选，再验真实Home申请、授权与工作区；不重复本轮容量/恢复全链，也不盲删4GiB试验卷。

# 原W1：原生回报成功，长任务真的续租

继续0554f87原工作树/已有分支，保留未跟踪QA与CUDA成品。直接读：
`/home/jay1an/coder/development/docs/reports/COORDINATOR-R16H-REVIEW.md`
`/home/jay1an/coder/development/docs/coordination/SSD-TASK-WIRE-R16H.md`（2026-11-20补充）。

原RealMount/目录归属/project/文件恢复等已过部分保留。本轮不重做旧矩阵，交**未经手工改包的实际Client/Runner回报**。

1. report和renew必须带task.owner_id及固定配置revision/lease/attempt/worker_id；在发送前校验完整，不能payload覆盖任务身份。backend_evidence保持类型化JSON对象，**不要按W5诊断把它json.dumps成字符串**。W2改真实结构体并严格核验，双方按同一对象联调。
2. 对齐证据：从实际适配器结果生成backend_id/node/mountpoint/storage_root/UUID/UID/GID/project、项目继承/owner、硬额度/inode与export读回。别只复制task里的预期值当“已验证”；report READY后是后端成功、空间先PROVISIONING，W3绑定后才可挂载。
3. 当前只有renew方法、循环没调用，且缺owner导致续租不能通过。实际长任务运行时持续续租；失租/改代次停止、不发布过期NAS结果；重启/重放同任务不重复执行。增加短租约+慢合成操作的正例/失租负例，不固定睡5分钟测试。
4. 固定backend_id和backup_profile_id与本机受保护profile匹配，保留node/mountpoint/root/UUID检查。生产NAS目标须确认挂载或远端提交，掉挂不能mkdir成一份本地成功备份；临时本地替身明确synthetic。源数据/上一备份保留，sync结果不夹带effective额度。
5. 用W2**最新实际小ref**（不是旧review-r16g快照）启动本机handler/服务＋新随机PG，登记匹配合成backend/owner身份，从公开API发任务→原生Client/Runner→report。一次provision、W3绑定后一次sync→新目录恢复/失败重试；原Client必须自己成功，不在测试里修它的body。

本机合成进程与随机测试库已获任务授权，不属于真实集群/现网数据库；不要再因此跳过联调。无需root/真实NAS。交`docs/reports/W1-R16I.md`，列实际三方ref、原Client成功、续租/失租与文件读回；原目录分工、无root/SSH/kubectl/真实数据/新worker/自动消息边界保持。

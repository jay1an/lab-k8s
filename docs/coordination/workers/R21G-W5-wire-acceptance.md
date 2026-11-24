# 原W5：只验实际接线剩余断点

等W2/W3本轮小提交可组合后发送，沿用原验收树。先读中央ROUND21G-CLOSE-LOOPS及统筹R21G复核；此前通过项接受，不重复全矩阵。

临时PG+真实Policy HTTP+真实Runtime循环+按W1官方schema的Kube替身，验申请→Namespace/PVC→由产品执行/观察初始化→真实回报→Home Ready；不能注入initialized=true或测试自己发终态。backup claim实际非404，lease恢复/重复/错owner拒绝。

真实Snapshot ready/source时间→Backup完成时间→W2 report成功，补原source_snapshot_at:null被拒负例；PV名与CSI volumeHandle故意不同，不能仍写错卷。自动设置实际关联RecurringJob，停计划保历史，定期结果确实更新正确owner上次成功。

W4通过真实producer JSON/LiveApi验active与backup_id、运行中禁重复和刷新、target未配置阻断，不能让fixture自改字段掩盖错配。另验身份注册同值幂等/不同值409。W1核对下载实际缓存与缺项，不因镜像没完阻塞代码验收。

报告W5-R21G：明确代码通过/真实CSI待验/实际失败，不把“做过验收”写成全部通过。无sudo/SSH/真实集群/Secret/下载，无SHA/回退包/旧全矩阵。

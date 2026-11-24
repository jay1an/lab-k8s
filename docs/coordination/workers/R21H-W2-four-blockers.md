# 原W2：一次关闭W5四项真实阻断

现在开始，原w2-round6-auth-evidence，只改Policy/contracts/r21及报告。读中央ROUND21H-PILOT-READINESS和W5-R21G。

1. ClaimHomeBackup SQL改按h.coder_user_id=b.owner_id真实键关联；随机PG+真实HTTP测空队列、有任务、租约/恢复、错误owner，不能只编译或Store fake。
2. LAB_HOME_BACKUP_TARGET在真实cmd/config读取并注入Server.HomeBackupTarget，空值禁用；用实际二进制+环境启动验证settings/POST，不在测试里直接设Server字段代替。
3. desired Home输出真实settings的backup_enabled/backup_frequency，默认关闭；真实PUT后GET desired变化，Runtime能投影RecurringJob，不只handoff声明。
4. Longhorn READY去掉PV固定lab-home-uuid要求，逻辑claim/owner、动态PV、PVC UID和CSI handle分清；与初始化/既有绑定校验，不能放松错owner/PVC实例拒绝。测试用pvc-随机uuid，不改fake PV名字迁就旧逻辑；重复/重绑定正确。

先交小ref及contracts/r21/HANDOFF-R21H.md给W3。随后真正组合当前W3：Home初始化→动态PV READY→手动backup claim→snapshot source/completed→READY/last_success、设置→RecurringJob。错租约/失败保时间做必要目标，不把未实现全部标现场。

保已接受身份稳定/前端DTO/CPU账本，不重跑认证GPU全矩阵。无真实库/Secret/集群/下载，报告W2-R21H。

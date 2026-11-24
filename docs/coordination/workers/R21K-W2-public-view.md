# 原W2：只收口公开备份DTO

现在开始，原w2-round6-auth-evidence，只改Policy公开view及目标测试，读中央ROUND21K-TWO-SMALL-FIXES与W5-R21J。内部claim/report与DAO不重写。

添加一处可复用的公开白名单backup view，保W4已用backup_id/status/trigger/generation/consistency/source/completed/error/created/updated/files/bytes等字段。公开POST /me/home/backups、GET列表items/active/latest、GET/PUT settings内嵌active/latest均用该view，不直接序列化内部HomeBackup。移除attempt/lease_id/leased_until/lease_until/worker_id及不需要的内部claim/volume字段，null/零值也不能仍带这些key。

随机PG+真实HTTP目标验PENDING、RUNNING、终态的所有公开返回递归不存在上述内部key，active/latest/成功时间/target字段不变。内部claim仍返回完整租约，report fencing保持。交小提交及W2-R21K短报，不重跑主链/认证GPU矩阵，无真实库/集群/Secret/下载。

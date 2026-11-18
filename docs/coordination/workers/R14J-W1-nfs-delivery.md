# 原W1：最后接入NFS的三个具体缺口，原恢复修复已通过

R14H的52项、带UID恢复已在中央通过，Runtime时间修正也通过。不再重做它们，不新增worker。

准备真实两用户NAS接入时，中央新增 `services/lab-storage/tests/test_coordinator_nfs_delivery.py`，真实Provisioner+ExportManager+临时fragment，只有kernel/Kube与exportfs进程为fake。三项当前失败：

1. `_export(user)` 每次只传当前一人给同一个 `lab-storage.exports`，第二个Home会覆盖第一个Home的导出行。必须保留其他已经管理/验证的Home；不能收集无绑定/未验证的任意目录，不改共享 `/etc/exports`。
2. `parse_exportfs` 只认path和client在同一行；path一行、下一行缩进client(options)的exportfs输出被忽略。支持同一path多个client的续行，不将其它path的client串入当前用户。
3. ensure返回state=MISMATCH时Provisioner仍把task/user标成READY并缓存，之后原任务重试也不重新导出。导出读回未通过必须失败/可重试，不报告READY；修好读回后同任务可恢复。

请只修NFS这条末端接线，不重写allocator/resize/租约/认证/安装器。同步中央新QA文件并保留原断言，跑3项及既有storage/NFS相关测试。允许多用户原有导出保留、真实验证后READY；无root、无现场NFS/库/集群写。统筹同时先恢复Runtime，待本补修后再启用真实Home执行器，不把已知覆盖导出问题交给用户root执行。交 `docs/reports/W1-R14J.md` 与独立提交。

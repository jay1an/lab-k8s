**当前暂缓：R34M工具未过统筹复核，等原W1/W2 R34P修订及统筹给出最终ref后再开始。无需现在运行旧交付。**

# 原 W5 R34N：收尾包短验，等待W1/W2 R34M交付后开始

沿用原W5，不新worker、不改产品，不root/真实账号/库/集群/NAS/用户数据写。中央ea84507为已实际迁移基线，最终测试对象用统筹合流W1/W2后给出的ref；不要提前按缺输入判失败，也不要重跑原11项/旧GPU矩阵。

只验此次operator退役链：

- W2精确旧成员ef9e04e7-5ecd-4248-8d0f-00eaf4a11286，保护r8-admin/r22；官方停/删工作区与真实观测释放前不得删账号或PVC，不SQL伪造释放。未知owner、多余工作区、失败/超时、重复执行均有明确停止或幂等行为。Coder owner维护身份不泄露、不变成普通成员角色；Keycloak只对应realm/user，TLS/跳转正确。
- W1 root工具默认无写、路径/角色/来源受限；合并Longhorn observer管理员映射保留其他用户，PV名与CSI handle不同仍能定位；NAS旧备份独立归档/小文件读回不强制UID0、不覆盖nas-main；失败保留源，仅清理自建临时挂载。
- retire执行须等统筹真实ready证据；旧consumer/预留/目标仍在则拒绝。不能用合成true认定现网已清。精确unit/exports/目录白名单，不碰Longhorn observer/internal tunnel/系统盘/计算/data/longhorn/r22数据；compute只退旧路由。

普通用户fixture即可覆盖新的危险边界，清理自己资源；不做全SHA，不新建平台/身份服务。真实主机和账号执行仍属用户/统筹联合窗口，报告区分工具测试通过与现网退役完成。

交docs/reports/W5-R34N.md及短QA/ref，本地提交不push。若缺的是统筹尚未执行的现场步骤，列为待现场，不自动派产品返工。

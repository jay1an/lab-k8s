# 原 W5：R21 功能增量验收（等首条链路可运行后再发送）

沿用既有QA工作树，不改产品、不新worker。输入中央 `/home/jay1an/coder/development/contracts/R21-LONGHORN-HOME.md` 与W1–W4本轮小提交/报告；不要求全UI和备份功能都完成才开始。只针对交付的实际源码/真实入口测，不用自造成功标记代替实际执行。

先组合验证一个闭环：配置Home→namespace/PVC与可信观察→Ready→两个同owner workspace共卷→stop/delete保PVC；错owner/UID/claim拒绝。再验扩容待观察→成功、用量未知、备份成败/成功时间、门户提交后刷新。临时库、真实HTTP、实际Controller配K8s替身可用；标清本机结果不等于现场CSI已过。

真实现场清单只留必要目标给统筹用户：两用户不同小容量、本人两节点共读写、跨用户拒绝、停止一个另一个继续、重建保文件、写满后拒绝/扩容后继续、control备份恢复新卷、单副本失联状态。不可由worker自行部署/造真实账号或触发故障。

不验整包SHA/树一致性，不重复认证/GPU全矩阵，不因没有回退包而拒绝。普通低影响界面改动不加测试门槛；危险默认值/身份/容量/数据生命周期必须有针对性的实际反例。缺陷给最小复现、具体预期和文件，不把待现场的正常前置列成开发代码bug。

工具可复用 `/home/jay1an/coder/tools/go/bin/go`、`/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin` 及已有临时PG/QA runner；只清自己创建资源，不停共享PG。无root/SSH/真实集群/真实DB/Secret操作、无新下载。写独立 `docs/reports/W5-R21.md`，短列通过/真实失败/现场未验即可。

# 原 W5 R34J：补实际 Runtime 初始化/READY 协议链

沿用原W5，不新worker、不改产品。中央产品基线`3324fb07ae0c3026cce2d3ae0319efb995d602db`；后续协调文档不改变产品。先读当前STATUS及W5-R34H，已过6suite/对象核对不反复重跑。

可与W2 R34J同时开始；只补原R34H第2项尚未执行的QA：

1. 自有随机PG/实际Policy HTTP，通过正常`/internal/v1/storage/home/identities`登记10000/10000/r8-admin，不SQL填identity/READY。合成旧Home仅作fixture，说明非真实用户数据。
2. 实际begin→COPYING拒绝启动→switch创建任务。跑真实`services/lab-runtime/internal/controller/home_task.go`的processHomeTask及Policy客户端（可Go overlay测试，不能只Store Claim）；经过正常`/tasks/{id}/init`，重取正常desired state/任务观察，最终由实际controller/report链提交READY；核对owner/claim/UID/GID10000/100GiB/后端。
3. Kube/CSI可用自有fake API提供已绑定/成功initPod观察，明确“协议测试，未验证物理CSI/挂载”。不绕init/final report、不SQL置READY。若真实链失败，交第一个失败调用/响应/字段及最小复现，统筹再派对应产品修订。
4. 最终角色用例等W2具体提交，在隔离候选叠加后验证platform_admins正反例。actor当前已用于审计，原报告误判统筹已注记，保留原报告不覆盖。

交本次短QA/结果和docs/reports/W5-R34J.md，本地提交不push。真实source空盘检查/物理CSI/迁移/旧NAS退役仍属联合窗口，不将尚未执行的现场动作当代码失败。

无sudo、真实集群/库/Secret/NAS/账号/用户目录/工作区操作，无下载/全SHA/旧大矩阵，不自动联系其它会话；清理自己的临时资源。

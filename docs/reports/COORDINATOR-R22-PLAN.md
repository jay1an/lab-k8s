# R22：新 NAS 与真实用户 Home 联调安排

2026-11-25，Asia/Singapore。用户提供恢复后的网络和NAS扩容事实，要求继续安排工作。已将当前容量更新为30000000MB（实测约31.46TB/28.61TiB、可用约31.24TB/28.41TiB）；未分配约8147832MB为推算。25000000MB及旧精确字节数移作历史，不假造本轮精确容量。

## 本轮实际核对

只读K8s确认control .205、compute .210/.211三节点Ready；生产Longhorn target仍为default、URL为nfs://192.168.1.205:/data/lab-longhorn-backup、available=true。实际Volume CRD含backupTargetName，Backup CRD无该字段；当前lab-home-longhorn class参数无backupTargetName、Retain保留。摘要在target/review-r22-nas/live-readonly-inputs.json。

官方1.13文档确认支持多backupstore与StorageClass.parameters.backupTargetName，参数仅用于新卷，不会自动改已有卷。因此新NAS先用独立nas-main target和独立测试卷，不替换default；正式新Home的class接线放到NAS恢复通过后再做准确发布步骤。只改Policy URL不足以证明备份进入NAS。

本轮未重新挂载NAS、重跑基础IO、写NAS数据、创建账号/卷、切目标、改class/网络/服务、停止旧NFS或删除兼容路由。NAS用户映射/隔离仍未验，临时*(rw)沿用用户决定。

## 派工与依赖

原W1/W2/W3现在并行，提示词在docs/coordination/workers/ROUND22-NAS-HOME.md：W1新NAS独立备份/恢复和class小handoff；W2两个新OIDC成员/不同小容量Home的真实API输入；W3沿既有代码制作真实Home/CPU共享与隔离的执行包。W1/W2先交小输入给W3，最终三方齐再交原W5定向验收。W4暂停，无新worker或自动消息，不重跑已过矩阵/额外SHA/重下镜像。

真实现场顺序：NAS独立小卷备份恢复→两个新用户的Home初始化与跨节点/跨用户验证→门户备份状态/工作区停止重建→让新Home选择NAS目标。旧两用户100Gi NFS Home、原CPU工作区、历史备份及其兼容路由继续保留；后续旧Home迁移和control临时NFS退役另按实际引用/停写步骤处理。

来源与执行门槛见contracts/R22-NAS-HOME-PILOT.md。三worker只交可审阅材料/定向本机结果；具体现场范围准备齐后由统筹和用户执行，不把本轮“安排”当成worker拥有生产写权限。

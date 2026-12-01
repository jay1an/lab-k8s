# 原 W3 R31：启动耗时分析、资源采样接线与公共 NAS 挂载候选

沿用原工作树/分支，不新开 worker。共同已验收产品基线 ee26138（Policy R30K 已上线）；安全同步中央所需产品，保留未提交改动。先读 AGENTS.md、docs/coordination/WORKSPACE-OBSERVABILITY-NAS-R31.md 和本提示词。仅改负责目录，不改其他 worker 产品；顺带本地 Git 提交，不推 main、不部署。root/主机/集群写留统筹与用户，禁止为测试启停现有工作区或改个人文件。只跑本轮目标测试，不历史全矩阵/全包 SHA；下载先复用缓存和可信镜像源，代理最后，合计限速 5 MB/s。

## 负责范围

仅 Runtime/准入、受控 Terraform 模板、部署与操作准备。不要改 W1 工具、W2 Policy、W4 Portal。NAS仍外部192.168.1.201，绝不加入K8s；个人盘保留Longhorn，旧NFS兼容路由保留。

## 启动耗时

现网已有用户自行启动的 harlequin-caribou-9，Pod在t4-02，8CPU/16Gi/0GPU；禁止为了测速停止/重启它。
真实时间UTC：Coder job 11:18:24.873→11:19:41.851（约77s）；Pod 11:18:39创建/调度，11:19:24 AttachVolume成功，11:19:25容器运行；share-manager 11:19:09创建、11:19:10运行、11:19:20 Ready；所有镜像命中缓存。用户56.07s是apply某阶段，不能混成完整job或Agent就绪。
读公开源码/只读事件与必要脱敏日志，拆出Pod创建后30s才创建share-manager的等待原因。交时间线、冷/热路径区别与可优化的具体等待项；单次样本不能承诺固定启动SLA。若有明确多余轮询再小修/定向验证；不为提速删share-manager、跳过真实卷Ready、改NFS锁恢复、改副本数、永久加keepalive Pod或取消准入。没有额外等待缺陷可以只交结论/建议，不硬改。

## W1采样/命令接线

先独立处理耗时和NAS；W1固定脚本接口后，在main.tf受控引用 workspace_runtime_v1 metadata，owner/workspace/volume与当前Agent/Pod关联由官方数据源/DownwardAPI提供。CPU/mem现有coder stat本就容器感知，不误加 --container。把workspace-status接到普通SSH/网页终端PATH，提供不改用户名/Home权限的候选更新包；不要求用户寻找随机Coder二进制路径。应用观测时新模板版本需用户择时更新，禁止自动重启现有实例。

## NAS公共数据

当前模板enable_public_volumes=false，仅个人Home挂载；原有 /models、/datasets PVC路径可复用。准备静态PV/PVC，分别只指192.168.1.201:/nas/models与:/nas/datasets，Retain，Pod及PV/claim只读，不把/nas整体挂给用户，不暴露longhorn-backup/platform-backup。首轮仅A/B两个已核验owner namespace。公共数据不计个人盘容量；archive写入按项目ACL另做，不在本轮裸开公共写。
与W2接服务端批准VolumeClaims，准入验证PVC所属受控公共目录、Pod/PVC所有使用点只读，拒别人的Home、备份PVC、任意NFS/hostPath或去掉readOnly的篡改；不能仅设置模板开关后绕过准入。NFS由CSI/kubelet宿主挂载，维持工作区直接访问NAS:2049和管理/备份接口的网络拒绝，不裸放LAN。目录99:99权限映射未经验证，交真实只读/写拒绝检查，不递归chown/chmod NAS或个人盘。
复用已有NFS CSI，不新增存储引擎。交默认只读的render/preflight/operator清单及测试；真实NAS/集群写、节点镜像导入/root留统筹，旧workspace是否更新由用户择时。

交 docs/reports/W3-R31.md 与代码ref，列明无需等待项、依赖W1/W2的最终项、只读结论/待现场项。先交启动结论，不因等W1而卡住全部任务。

# R22J 现场：Home、共享隔离、停止重建与手动 NAS 备份通过；Agent 连接待修

2026-11-26，新加坡时间。用户完成单镜像导入后，统筹在原 R22F 完整授权内发布 Runtime `28d2fd9…`，rollout Ready。没有新增执行范围、root 绕过、worker 或额外下载。旧八份 PVC 完整 UID/spec、四 owner、POD_NAME、门户与旧 default 备份目标保留，末尾单 Runtime 只读预检仍通过。

## 真实通过

| 检查 | 实际结果 |
| --- | --- |
| r22a Home | 1Gi RWX，PVC UID c982d44d-3c1f-4f5c-86bf-b2be0574947e，真实受控 init 后 READY/initialized=true，UID/GID31011 |
| r22b Home | 2Gi RWX，PVC UID 3315c31e-da01-4736-b7e2-90bdcc37c45f，READY/initialized=true，UID/GID31012 |
| 当前容量 | PVC/PV/Longhorn 分别1/2Gi；工作区实际文件系统总字节约1.02/2.04GB，扣除文件系统开销；未重跑写满矩阵 |
| CPU 容器 | 复用原 lab-cpu-small/v4 镜像，A1在t4-01、A2在t4-02、B1在t4-02，每个1CPU/2Gi；正常成员 Coder 会话创建，真实账本三条 COMMITTED |
| 同人共享 | A1/A2同一PVC跨节点双向 fsync 写读，数值文件 UID/GID匹配31011；B自己的盘读写为31012 |
| API 隔离 | B读A的Coder workspace 404，读A的管理员Home接口403 |
| 挂载隔离 | 以真实provisioner SA对B现有Deployment做纯server dry-run，试图改挂A claim；webhook明确以volume-claim-binding拒绝。未创建/修改越权工作负载；provisioner不能直接创建Pod的RBAC限制保留 |
| 网络隔离 | 从B容器访问A share-manager172.21.51.109:2049及NAS192.168.1.201:2049均Timeout；B集群DNS为正对照，自己的文件IO正常 |
| 停止重建 | A1经正常Coder停止，真实占用降到仅A2；原workspace重新启动产生新Pod UID，同Home标记文件保留，实际占用恢复两工作区 |
| 最终释放 | 三个测试workspace均已正常停止、无运行Pod；含A1重启在内共四条reservation均经正常观察自动RELEASED，两个账号CPU/RAM/workspace占用及预留归零；Home、文件及workspace元数据保留 |

首次工作区启动发现新namespace缺模板要求的 `lab-coder-ca`，已仅向两个测试namespace复制**现有公开CA** ConfigMap。没有换证书、私钥、认证规则或网关；该步骤已固化在 operator/prepare_workspace_ca.py，通用新用户自动配置仍后续工作。

## 正常用户手动备份

r22a 使用正常 HTTPS OIDC/CSRF 的 `/me/home/backups` 发起，backup ID `062ecc8f-9d64-483d-b898-d005419828ff`。Runtime 正常创建Snapshot/Backup并报告，Longhorn实际Completed/100%，源卷为当前Home，NAS URL：

`nfs://192.168.1.201:/nas/longhorn-backup?backup=home-backup-062ecc8f-9d64-483d-b898-d005419828ff&volume=pvc-c982d44d-3c1f-4f5c-86bf-b2be0574947e`

实际完成时间 `2026-11-26T05:41:58Z`（13:41:58 SGT），门户 `last_success_at` 与之相符；B的备份列表不含A任务。此前独立新NAS恢复试验已过，本轮没有再建恢复卷，没有冒称本次新Home已做完整恢复或应用一致性验证。自动定时备份未启用。

## 用户连接未通过，不能宣布完整可用

三个CPU Pod真实运行，**三个 Coder Agent 均未 connected**。严格连接等待明确失败后，独立执行了标记为 `create-storage-only`/`cycle-storage-only` 的存储试验；上述IO来自统筹授权的非root容器exec，不能写成正常用户终端/VSCode/Jupyter已通。

原因已实测：公开网关现在只监听192.168.1.205:443，生产模板却仍用hostAliases把Coder域名指向10.0.0.179；容器连接旧地址立刻Refused，新.205因Runtime网络策略仍只允许旧地址而Timeout。Runtime源码 workspacePublicGateway 仍硬编码旧IP。CA已正确配置，不能靠跳过TLS解决。内部Coder3000按设计不对workspace开放，未当成缺陷或放开。

只给原W3 [R22K提示词](../coordination/workers/R22K-W3-workspace-public-gateway.md)，修Runtime受控网关配置与正式CPU模板变量/新版本及白名单交接，统筹随后直接验，不新开W5轮次。保留旧10.0.0.179兼容路由供旧Home NFS使用，不改网关来绕过问题。

旧member workspace3aaf7f16…释放保护409仍是独立历史问题，未清旧对象/账本；本轮四条新reservation正常释放，不把日志声明成全干净。旧两用户Home仍control NFS100Gi，未迁移或删除。

## 复现与证据

操作器在 `deploy/coder-candidate/home-pilot-r22/operator/`：verify_homes.py、prepare_workspace_ca.py、cpu_trial.py、isolation_trial.py、manual_backup.py。状态/证据仅在 `target/prepare-home-r22f`，凭据private0600、不进Git/输出。关键证据：homes-ready、cpu-trial-state、cross-owner-mount-rejected、cross-owner-network-result、real-owner-manual-backup-complete、final-trial-reservations、各账号all-stopped-usage和workspace-new-network-diagnosis。当前阶段是**存储链通过、正式用户连接待修**。

# R14H修订通过，Runtime新镜像待导入；Home仅余NFS接线修订

2026-11-18，新加坡时间。本轮用户“已完成”对应原W1/W3 R14H修订。**没有本轮root/镜像导入或集群写；当前Policy/Portal保持已上线R14版本，Runtime仍暂停0，Home未READY。**

## 通过并保留

- W1 `8cb5690` →中央 `99cb077`：删除前保存可信claim UID，重试保留证据，真实UID下删PVC后/PV前中断可恢复；52项中央检查通过（含7项恢复/错卷检查）。不撤销绑定保护。
- W3 `522bac6` →中央 `111df24`：Lease固定UTC微秒，仅409视为创建竞争，403等实际错误可见。中央leader/controller/policy/project检查通过，包含真实leaseObject的MicroTime解析和原wire容量回归。
- 单独离线构建新Runtime，复用R10镜像层；`go version -m`确认revision=111df24、modified=false、amd64。镜像 `localhost/lab-runtime@sha256:1c14965d70a783e82f8f26f44bd1046535d2c3acdec8592a302fd0d0327364b0`。不重建已上线Policy/Portal或重下workspace/provider。
- 实际安装包临时目录演练、包外入口--help通过；/data ext4/prjquota、UUID与既有配置相同，约757GiB可用，专用存储根尚不存在，内部Policy可达。

## NFS新功能检查的3个实际失败

中央 `services/lab-storage/tests/test_coordinator_nfs_delivery.py` 走真实Provisioner+ExportManager+临时导出片段（无root/live I/O）：

1. 第二个Home创建成功后，同一导出片段只剩第二人，第一人的路径被覆盖删除。
2. exportfs的path独立一行、client/options在续行时，读回解析漏掉路径，验证失败。
3. 导出读回缺失（MISMATCH）仍完成READY任务并缓存，无法按原任务正常重试修复。

日志 `target/prepare-home-r14h/evidence/nfs-delivery.log`；3项均为明确失败，不是旧认证/整包SHA返工。只交原W1 [NFS末端接线](../coordination/workers/R14J-W1-nfs-delivery.md)，W2/W3/W4本轮关闭，不新增worker。

## 具体接入包与执行边界

私有包 `/home/jay1an/coder/development/target/prepare-home-r14h`，单Runtime OCI、接受过的quota-helper、独立源码payload、默认只检查的 `home_ops.py`。4项操作检查通过；已知NFS失败会在任何host安装命令前阻断，不能误启用已知有错的Home服务。

本次给用户的终端命令**仅 `--phase import --execute`**：导入单个Runtime镜像。收到实际imported证据后，统筹执行 `--phase runtime --execute`，只恢复已有Runtime并等待真实两NamespaceReady及精确storage quota；不手写Lease/NamespaceReady、不操作个人目录。当前尚未导入。

后续NFS修好后再解除Home阻断、更新冻结payload并启用host阶段：真实NamespaceReady前置→最小RBAC与独立storage SA凭据→安装执行器→实际目录/内核硬限额/NFS/Retain绑定→既有pending任务回报。storage kubeconfig不复制管理员凭据。实际Kube入口为 `https://lab-k8s-api:6443`，已读回并解析到10.0.0.179。

操作准备还确认当前runner在进程内调用Provisioner，因此其原空capability/只写state目录不能执行实际存储任务；同executor需要限定的quota/目录/NFS状态权限。`deploy/storage/candidate/r14h-host.conf`补部署覆盖（含@system-service缺少的quotactl），尚未安装到systemd。该配置将在联合现场验证，不把静态通过写成实际Home通过。

原预算/任务/身份、所有个人文件和旧卷、网关、门户identity配置保留。新root步骤仍由用户终端执行，密码不入对话。目标顺序继续为真实Runtime→Home→限定准入/CPU生命周期，不重做旧矩阵或发布封装。

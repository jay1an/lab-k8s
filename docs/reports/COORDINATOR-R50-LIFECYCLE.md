# R50 发布权限与卷生命周期演练

2026-12-19。中央 d1ab0542，产品 796a0d17。真实隔离演练通过，候选准入离线复测有阻塞。正式交换区、日备、webhook 仍关闭。

## 真实集群验证

统筹运行 python3 -IBu scripts/operations/exchange_lifecycle.py。该脚本会新建 restricted 命名空间、默认双向拒绝策略、临时账号与限定 RoleBinding、临时存储类及专用合成卷，需现场权限。没有修改 NAS 配置或现有用户命名空间。此次名称 r50-check-134b6b4932db。

1. 将候选初始化 Role 和绑定定向新命名空间，使用 Kubernetes 身份模拟执行授权检查及 API 创建请求。可创建 PVC 和初始化 Pod、删除指定初始化 Pod。不可删除工作区 Pod、删除 PVC、创建 PV、读取 Secret 或创建 Deployment。未生成长期凭据。
2. 实际 10Gi Longhorn RWX 双副本卷的 PV 名、CSI 句柄均为 pvc- 加 PVC UID，claimRef 一致。初始化在非 root 身份成功，读取初始化证据后由受限身份删除指定 Pod。用缓存 Python 镜像和只读 ConfigMap 运行 W1 入口，未加载正式初始化镜像。仅临时类为 Delete，生产候选保持 Retain。
3. 先在 T4-01 写入，删除写入 Pod 后从 T4-02 只读挂载取回。完全卸载后在 T4-02 重新挂载，确认原内容仍在，再写入不同版本，反向重测。每轮均检查两个健康运行的副本、唯一只读 Pod 和字节一致。仅测试合成单文件。
4. 从只读卷复制到内存暂存区，使用临时独立密钥手动调用实际 schedule/backup_entry.py 两次，NAS 上得到两个不同快照。撤销 RoleBinding 后，初始化账号创建 Pod 和 PVC 均被拒绝，原 PVC UID 不变。分别在新的内存目录恢复两个快照，SHA-256 全部吻合。未测试生产定时器、永久密钥、真实学生撤权或已打开文件的强制关闭。
5. 复核命名空间、存储类、PV、Longhorn 卷已移除。原有工作区两个 1/1，Cloud 4/4，四份 home 备份均在 30 小时内。

## 候选准入的独立检查

以下结果来自本地模拟 Kubernetes API，不代表集群真实放行或拒绝这些请求。未注册候选 webhook。

- bash scripts/review/r50/pilot.sh --central --lifecycle 下 Pending 和 RevokedRecreate 通过。Ready 的绑定控制器仅更新绑定元数据时被 403 拒绝。UIDMismatch 在模拟旧新 UID 不一致时却通过。reviewExchangeVolume 对所有 PVC 操作要求 pending；UPDATE 中 other 和 meta 均取自 newObj。后者是防御性测试，未在真实集群更换 UID。
- 只在临时副本把 DAV Deployment 提交者改为 system:serviceaccount:lab-publisher:exchange-dav，依旧使用原合成身份和镜像，Handler.Review 返回 403。现有初始化账号按设计无 Deployment 权限，候选 handler 仅配置一个发布者。原有组合用同一模拟发布者，不能证明分离后可用。需要独立配置 DAV 身份和授权，不扩大初始化账号权限。

[W3 修订任务](../coordination/workers/r50-exchange-07/W3.md)。下轮复验原始及服务端默认清单、权限分离和生命周期，再决定是否启用隔离 webhook。

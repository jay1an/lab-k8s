# 控制面接入与 Coder 高可用

当前使用一台 `lab-control-01` 和一个 stacked etcd 投票成员。两台 T4 计算节点承载工作区，Calico 提供网络隔离。控制节点故障期间，Kubernetes 无法调度、修改资源或恢复工作负载。

## 扩展到三个控制节点

- 将稳定的 Kubernetes API 入口交给可切换的负载均衡服务，复核 API 证书 SAN、节点间网络和健康检查。Coder 的 HTTPS 和 WebSocket 使用独立内网入口。
- 先验证 etcd 备份恢复，再按 kubeadm 对应版本加入第二、第三台控制节点。将三个 etcd 成员分布在可用的独立故障域。三成员需要两票，可容忍一个成员故障。两成员的迁移阶段两台都需在线。
- 验证控制节点角色标签、污点和工作区调度。工作区留在计算节点。PostgreSQL、NFS、镜像仓库与网关分别维护容量、备份和恢复方案。

### Coder 的高可用

- Community 部署使用一个可重新调度的 `coderd` 实例。先把服务、Terraform 和运行文件打包为可重建镜像，再将 Coder PostgreSQL 从临时卷迁到持久存储，恢复验收时核对账号和工作区 ID。
- Kubernetes 重建单实例后，Service 在新实例就绪时恢复流量。节点失联或网络分区时，确认原实例已停止后再接管。实测已有 agent、浏览器终端及 WebSocket 重连，并记录恢复时间。
- Coder 官方多副本故障切换需要 Premium。部署需要统一 HTTPS 入口、具备故障切换能力的共享 PostgreSQL 主库和分散放置的 `coderd` 副本。每个副本需能访问集群 API 和所需中继。 [Coder 高可用](https://coder.com/docs/admin/networking/high-availability)
- 当前单机 NFS 是独立故障点。分别验证控制节点下线、Coder 重启、数据库恢复和工作区重建后个人卷读回。GPU 进程由应用保存训练检查点。

## 计算节点接入预检

在已确认 Kubernetes 上下文的机器上运行。每台已确认的计算节点使用一个 `--node`，每台控制节点使用一个 `--control-node`。

```sh
python3 scripts/check-compute-node.py --context "$KUBE_CONTEXT" \
  --control-node "$CONTROL_NODE" --node "$COMPUTE_NODE" \
  --workspace-image "$CPU_IMAGE_BY_DIGEST"
```

核对 Ready、压力状态、角色、架构、调度标签、污点、Calico、NFS CSI 注册和 `fsGroupPolicy=None`。镜像按完整 digest 核对缓存。预检通过后，在目标计算节点实测 NFS TCP 连通、PVC 挂载、硬配额、共享只读和普通 Pod 的网络隔离，再发布 Coder 模板。[NFS 节点接入](NFS-PILOT-ACTIVATION.md) · [Coder 部署手册](../deploy/coder-pilot/README.md)
